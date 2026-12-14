# Evaluation design and statistics for domain-generalisation experiments

## 1. Best-practice evaluation for site generalisation: leave-one-centre-out vs site-preserved CV; per-site metrics; worst-group/site performance; calibration under shift

### Takeaway
Report per-site (per-centre/scanner) metrics plus a worst-site aggregate alongside the pooled number; use leave-one-centre/scanner-out as the primary generalisation protocol and site-preserved CV only as a secondary/model-selection estimate; temperature scaling fitted in-distribution does not transfer under shift (ensembles degrade more gracefully); with N≈30 slides, ECE estimates are noisy, so report reliability diagrams, Brier/NLL and CIs rather than a single ECE value.

### Cited Findings
- WILDS (Koh et al., ICML 2021) formalises two shift types — domain generalisation (train/test from distinct domains) and subpopulation shift — and its Camelyon17-WILDS split trains on 3 hospitals and validates/tests on held-out hospitals, i.e. a leave-hospitals-out protocol; standard training gives substantially lower OOD than in-distribution performance and the gap persists under existing DG methods — [PMLR](https://proceedings.mlr.press/v139/koh21a), [arXiv](https://arxiv.org/abs/2012.07421), [blog](https://ai.stanford.edu/blog/wilds).
- A 2026 multicentre pathology-FM benchmark explicitly recommends source-level (leave-centre-out / leave-scanner-out) evaluation because standard random k-fold CV mixes sources between train and test and overestimates performance under centre shift — [MDPI J Imaging](https://www.mdpi.com/2313-433X/12/8/381).
- A leave-one-centre-out (LOCO) study on CAMELYON17 (retrain from scratch holding out each centre in turn) shows LOCO Dice below the standard mixed split (mean paired drop 2.48 pp, 95% CI 2.19–2.75), directly quantifying the optimism of mixed splits — [PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC13766259).
- The computational-pathology DG benchmark (Zamanitajeddin et al., arXiv 2024) compares three DomainBed-style model-selection scenarios — training-domain validation, leave-one-domain-out validation, test-domain (oracle) validation — and adopts training-domain validation after Gulrajani & Lopez-Paz's finding that it performs best; reports CAMELYON17 results per centre and notes ERM is competitive with SOTA DG methods — [arXiv HTML](https://arxiv.org/html/2409.17063).
- Worst-group accuracy is defined as the minimum accuracy over groups, WG := min_g E_{(x,y) in g}[y = ŷ], and is the standard metric for spurious-correlation/subpopulation-shift evaluation (Sagawa et al. 2020 lineage) — [arXiv](https://arxiv.org/html/2306.11957v5).
- Group DRO (Sagawa et al., ICLR 2020) minimises worst-case training loss over pre-defined groups, but naive application to overparameterised nets fails (they fit everything); coupling with stronger-than-typical L2/early stopping gives 10–40 pp worst-group gains while keeping average accuracy — [arXiv](https://arxiv.org/abs/1911.08731).
- Ovadia et al. (NeurIPS 2019) benchmarked predictive uncertainty under dataset shift across modalities: calibration quality degrades under shift; post-hoc calibration that fixes in-distribution calibration does not reliably transfer; deep ensembles (even ~5 models) are the most robust to shift — [NeurIPS](https://proceedings.neurips.cc/paper/2019/hash/8558cb408c1d76621371888657d2eb1d-Abstract.html), [arXiv](https://arxiv.org/abs/1906.02530), [Google blog summary](https://research.google/blog/can-you-trust-your-models-uncertainty).
- Guo et al. (ICML 2017) showed modern nets are miscalibrated (depth/width/BN matter) and that single-parameter temperature scaling on a validation set is surprisingly effective without changing accuracy — but the fit is on in-distribution validation data — [PMLR](https://proceedings.mlr.press/v70/guo17a).
- Nixon et al. (CVPRW 2019 / arXiv 1904.01685) showed ECE has pathologies: it uses only the max predicted probability, is sensitive to binning choices, and the rank ordering of recalibration methods changes with the metric; they recommend class-conditional evaluation (SCE/ACE), L2 norm, and adaptive binning — [arXiv](https://arxiv.org/abs/1904.01685), [CVPRW](https://openaccess.thecvf.com/content_CVPRW_2019/html/Uncertainty_and_Robustness_in_Deep_Visual_Learning/Nixon_Measuring_Calibration_in_Deep_Learning_CVPRW_2019_paper.html).
- Kumar et al. (NeurIPS 2019 spotlight) proved popular recalibration (Platt/temperature scaling) is less calibrated than reported and its true calibration error cannot even be estimated from the fitted form; their scaling-binning calibrator needs O(1/ε²+B) samples vs O(B/ε²) for histogram binning, and a debiased ECE estimator needs O(√B) instead of O(B) — directly relevant to N≈30-slide calibration claims — [NeurIPS](https://proceedings.neurips.cc/paper_files/paper/2019/file/f8c0c968632845cd133308b1a494967f-Paper.pdf), [arXiv](https://arxiv.org/abs/1909.10155).
- CLAIM 2024 (Tejani et al., Radiology: AI) requires: reporting the level at which partitions are disjoint (item 20), intended test-set sample size with justification/power reasoning (item 21, e.g. AUC with a target CI width), and statistical uncertainty on all performance metrics (items 29/37) — [RSNA](https://pubs.rsna.org/doi/10.1148/ryai.240300), [PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC11304031).

### Inferences
- Proposed experiments section should pre-register LOCO-Centre (CAMELYON16/17) as the primary DG estimate, per-centre AUC/ECE + worst-centre as co-primary, and site-preserved CV only for model selection / as a secondary estimate — this matches both WILDS practice and the 2026 pathology-FM benchmark recommendation.
- With a 30-slide held-out set, single ECE numbers are not credible on their own (Kumar sample-complexity results); report temperature scaling fitted on dev, then ECE + reliability diagram + Brier score on held-out with bootstrap CIs, and state the limitation explicitly.
- The proposal's λ-selection rule (argmax Perf − k·Inc) mirrors Henriksen's c-index − 0.627·Inc precedent (ID per proposal context) and the WILDS/DomainBed practice of training-domain validation; keep oracle test-domain selection out of the protocol.

### Gaps
- No source found that gives a pathology-specific minimum-slides rule for stable per-site ECE; the proposal should justify its calibration reporting via Kumar/Nixon sample-complexity arguments rather than a field threshold.
- Could not verify within budget whether TRIPOD-Cluster (Debray et al., BMJ 2023) adds requirements beyond TRIPOD+AI items 12e/23 relevant to centre-heterogeneity reporting — flag for the report writer to check.

## 2. Statistical comparison with few slides/sites: corrected resampled t-test; variance-aware benchmarking; Demšar; DeLong for paired AUC; site/patient-clustered bootstrap; power for ΔAUC 0.03–0.05

### Takeaway
For repeated-CV model comparison use the Nadeau–Bengio corrected resampled t-test (variance inflated by n_test/n_train), never a naive paired t over folds; for two models on one held-out set use DeLong's paired AUC test; for multi-model/multi-cohort claims follow Demšar (Wilcoxon signed-rank for 2 classifiers, Friedman + post-hoc for more) with the caveat that 3–5 datasets give very low power (Bouthillier et al.); expected ΔAUC 0.03–0.05 is at or below the detection limit of a 30-slide test set, so frame E3/E4 as estimates with CIs, not superiority claims.

### Cited Findings
- Nadeau & Bengio (NeurIPS 1999; journal version Machine Learning 52:239–281, 2003) showed overlapping training sets make naive resampled t-tests wildly anti-conservative, and proposed the correction replacing the 1/n variance factor with (1/n + n_test/n_train); statistic is t-distributed with n−1 df — [NeurIPS paper](https://proceedings.neurips.cc/paper_files/paper/1999/file/7d12b66d3df6af8d429c1a357d8b9e1a-Paper.pdf), [reference summary](https://www.metricgate.com/docs/nadeau-bengio-corrected-resampled-t-test), [implementations](https://github.com/hendersontrent/correctipy).
- Bouckaert & Frank (ICML 2003) calibrated resampling-based tests and provide the alternative ρ-formulation (ρ≈1/k for k-fold) used by correctR/correctipy — [ICML PDF](https://cdn.aaai.org/ICML/2003/ICML03-010.pdf), [correctR vignette](https://cran.r-project.org/web/packages/correctR/vignettes/correctR.html).
- Bouthillier et al. (MLSys 2021) model all benchmark variance sources (data sampling, init, augmentation, HPO) and recommend: randomise as many variation sources as possible, decide superiority by P(A>B) with uncertainty rather than mean comparison, and prefer resampling (out-of-bootstrap) over a single fixed held-out set for detecting small improvements; they explicitly note Demšar-style tests have very limited power on the 3–5 datasets typical in ML papers — [MLSys](https://proceedings.mlsys.org/paper_files/paper/2021/hash/0184b0cd3cfb185989f858a1d9f5c1eb-Abstract.html), [arXiv](https://arxiv.org/abs/2103.03098).
- Demšar (JMLR 7:1–30, 2006) recommends the Wilcoxon signed-ranks test for two classifiers and the Friedman test with post-hoc tests (plus CD diagrams) for multiple classifiers over multiple datasets — [JMLR](https://jmlr.org/papers/v7/demsar06a.html); García & Herrera (JMLR 2008) extend with adjusted comparable p-values for all-pairwise comparisons — [JMLR](https://jmlr.org/papers/v9/garcia08a.html).
- DeLong, DeLong & Clarke-Pearson (Biometrics 44(3):837–845, 1988) give the nonparametric U-statistics covariance estimator for comparing correlated ROC curves from the same cases; the paired z-test uses Var(diff) = Var(A)+Var(B)−2Cov(A,B), implemented in pROC::roc.test — [PubMed](https://pubmed.ncbi.nlm.nih.gov/3203132), [JSTOR](https://www.jstor.org/stable/2531595), [pROC docs](https://search.r-project.org/CRAN/refmans/pROC/html/roc.test.html).
- CLAIM 2024 item 21 explicitly points to AUC-based sample-size estimation for a target CI width as the accepted approach when no algorithm-specific method exists — [RSNA](https://pubs.rsna.org/doi/10.1148/ryai.240300).

### Inferences
- The student's existing stack (Nadeau–Bengio corrected repeated-CV t + Holm) is exactly the literature-recommended choice for the frozen-fold CV comparison; keep it, and add DeLong for paired V4-vs-baseline AUC on the 30-slide held-out set (paired by construction, so DeLong's covariance term buys power).
- For a ΔAUC of 0.03–0.05 with ~15+15 slides per class, the DeLong 95% CI width will almost surely cover zero (the student's own held-out V4 CI 0.653–0.960 spans 0.31) — so E3 must be written as estimation ("ΔAUC = x [CI]") with a pre-registered "no superiority claim from held-out" rule, consistent with the repo's existing wording discipline.
- Patient/cluster structure: slides from one patient (and one institution) are correlated; the bootstrap for held-out CIs should resample patients/sites, not slides — standard clustered-bootstrap reasoning; no pathology-specific citation found (gap below).

### Gaps
- No closed-form "slides needed for ΔAUC 0.03" rule was verified within budget; the defensible proposal text is a CI-width calculation (Hanley–McNeil/DeLong SE, as CLAIM item 21 suggests) showing what precision 30 slides buys. A power-curve figure (DeLong SE vs N for representative AUCs) would strengthen the proposal but was not produced here.
- Clustered-by-site bootstrap for AUC CIs in pathology: recommended on principle but no citable pathology source verified — mark as methodological choice, not precedent.

## 3. Label-free consistency metrics: Inc/Agr, CoV, Robustness Index, PLISM metrics, Jensen–Shannon attention agreement, pseudo-bags from paired patch datasets

### Takeaway
Inc (inconsistency) / Agr (agreement) come from the Henriksen et al. multi-scanner consistency study; CoV (coefficient of variation) is the ScanGen stability metric; the Robustness Index is from de Jong et al.; PLISM's WSI-scanner subset (>3,400 aligned patches over 91 stain×scanner combos) is the canonical paired public data for building pseudo-bags; Jensen–Shannon divergence between attention distributions is a standard, citable way to quantify attention-map agreement.

### Cited Findings
- Henriksen et al. (arXiv 2026, IDs per proposal context): downstream consistency loss over 8 FMs; model-selection rule c-index − 0.627·Inc on a multi-scanner tuning set; defines inconsistency Inc and agreement Agr between scanner views — [arXiv](https://arxiv.org/abs/2602.22347) — ⚠️ ID taken from proposal context; full text not re-verified in this session.
- Carloni et al., ScanGen (arXiv 2025, ID per proposal context): reports CoV (coefficient of variation of predictions/embeddings across scanners) as the stability metric — [arXiv](https://arxiv.org/abs/2507.22092) — ⚠️ ID from context, not re-verified.
- de Jong, Marcus & Teuwen (arXiv 2025, ID per proposal context): Robustness Index for pathology FMs; robust fine-tuning raised it 0.72→0.87 with +43% aggregate performance (Mascaret result per proposal context §2) — [arXiv](https://arxiv.org/abs/2501.18055) — ⚠️ ID from context, not re-verified.
- Ochi et al., PLISM (Scientific Data 11:330, 2024): 46 tissue types, 13 stain conditions, 13 devices; the WSI-scanner subset gives aligned multi-scanner patches suitable for paired pseudo-bag construction — [Nature Sci Data](https://doi.org/10.1038/s41597-024-03476-1) — ⚠️ DOI reconstructed from "Sci Data 11:330 2024" citation; verify before final report.
- Ryu et al., SCORPION (arXiv 2025, Zenodo data doi:10.5281/zenodo.16517924, per proposal context): 480 samples × 5 scanners = 2,400 aligned patches — [arXiv](https://arxiv.org/abs/2507.20907) — ⚠️ ID from context, not re-verified.
- Wilm et al. canine multi-scanner dataset (arXiv 2023, per proposal context): 44 samples × 5 scanners — [arXiv](https://arxiv.org/abs/2301.04423) — ⚠️ ID from context, not re-verified.
- Falahkheirkhah et al. (MIDL 2024, PMLR 227) use optimal-transport distributional alignment across institutions on Camelyon17 and show it preserves rare phenotypes better than global colour alignment — a citable precedent for distribution-level (not paired) invariance objectives — [PMLR](https://proceedings.mlr.press/v227/falahkheirkhah24a.html).
- Jensen–Shannon divergence as an attention-distribution agreement measure (AttAg = 1 − mean JS): JS divergence is the standard symmetric, bounded ([0,1] with base-2 log) divergence between discrete distributions; no pathology-attention-specific citation was verified — proposed as a methodological choice, cite Cover & Thomas or Lin 1991 in the final report (links not verified this session — gap).

### Inferences
- Pseudo-bags from paired patch data have a natural construction the proposal should state explicitly: for each aligned patch set, build one bag per scanner view using identical patch indices (no registration needed at feature level since embeddings are per-patch), then compute Inc/Agr/CoV across views and JS divergence across MIL attention vectors — this is exactly the proposal's E2 design and is methodologically sound.
- Precedent check for "pseudo-bags from paired data": no paper was found that uses this exact term; the closest citable precedents are paired multi-scanner patch datasets (PLISM/SCORPION/canine) used for consistency evaluation and the OT/batch-level alignment literature. State the construction as novel-but-minor, not as established precedent.

### Gaps
- Full-text verification of Henriksen (Inc/Agr definitions, the 0.627 coefficient), ScanGen (CoV definition), de Jong (Robustness Index definition) and SCORPION/PLISM exact patch counts was not completed within the tool budget — all arXiv IDs above come from the proposal context and must be re-verified (open the arXiv pages, confirm definitions and numbers) before the experiments section cites them.
- No verified precedent for attention-map JS agreement in MIL pathology; confirm or reframe as a new metric with a general-information-theory citation.

## 4. Generator-fidelity evaluation: feature-space translation metrics with precedent

### Takeaway
The proposal's E1 metrics (cosine similarity to the true twin, normalised gain vs an identity/affine baseline, top-k retrieval of the true twin) mirror HistAug's own generator-validation protocol (cosine + top-1 retrieval of the true augmented twin); add a linear-probe scanner-predictability check after mapping and a Fréchet distance on embeddings as distribution-level complements.

### Cited Findings
- HistAug (Boutaj et al., ICCV 2025; arXiv:2508.14588): validates its latent generator by cosine similarity between generated and true augmented embeddings (~80% UNI / ~90% CONCH at 20×, with 95% bootstrap CIs) and by top-1 retrieval — augment a patch's feature, retrieve over all image-augmented variants by cosine, and check the correct parameter/twin is top-1 (Fig. 5); also shows PCA trajectory alignment; generator trained at one magnification generalises to others — [arXiv](https://arxiv.org/abs/2508.14588), [ICCV page](https://openaccess.thecvf.com/content/ICCV2025/html/Boutaj_Controllable_Latent_Space_Augmentation_for_Digital_Pathology_ICCV_2025_paper.html), [code](https://github.com/MICS-Lab/HistAug).
- HistAug's supplement reports mean cosine similarity with 95% bootstrap CIs over 10,000 patches per dataset and feature-extractor invariance controls — a directly reusable reporting template for E1 — [supplement](https://openaccess.thecvf.com/content/ICCV2025/supplemental/Boutaj_Controllable_Latent_Space_ICCV_2025_supplemental.pdf).
- FEATMAP-style global affine alignment (per proposal context §3/Direction B baseline) and ComBat-type batch correction are the standard "cheap baseline" family the generator must beat; the proposal's Gain metric (normalised improvement over identity) is the right framing but no FEATMAP primary source was verified this session — gap.
- Linear probing of site/scanner from features is established evidence of site fingerprints: the proposal context cites ~88–98% site predictability from FM features and >97% source accuracy on CAMELYON16 after stain normalisation (Howard 2021 lineage) — primary sources not re-verified this session — gap.
- Fréchet-distance-on-embeddings (FID-style) is standard for generative fidelity in image space (Heusel et al., NeurIPS 2017 — link not verified this session); its embedding-space analogue for feature translators has no verified pathology precedent — propose as auxiliary, not primary.

### Inferences
- E1 should be specified as: Fid = E[cos(G(h_s,e_s′), h_s′)] with bootstrap CIs (HistAug template: 10k patches, per-organ breakdown, in- vs out-of-distribution organs marked); Gain = (Fid − Fid_identity)/(1 − Fid_identity); top-k twin retrieval accuracy; all vs three baselines (identity, mean-translation, global affine) exactly as the proposal states. This is the best-supported part of the design.
- Add "linear-probe scanner AUC before vs after mapping" as an E1 auxiliary: a good G should make mapped source features indistinguishable from true target features (probe AUC → 0.5) while preserving class signal (tumour probe stays high). This directly operationalises the proposal's Z ⊥ d | y target condition.
- The proposal's gating rule ("if G is not better than affine, the rest loses its basis") is methodologically correct and should be pre-registered as a go/no-go milestone.

### Gaps
- FEATMAP and EXPOSE primary sources (metrics, code, exact affine protocol) not verified — needed to implement the affine baseline faithfully.
- No verified precedent for FID-on-embeddings as a scanner-mapping metric; keep it auxiliary or drop it.
- Heusel et al. 2017 FID link not fetched — add if the final report keeps the Fréchet metric.

## 5. Pre-registration / reporting standards relevant to medical AI: what a student proposal should state

### Takeaway
A student proposal should commit to TRIPOD+AI (BMJ 2024, 27-item checklist) for prediction-model reporting, CLAIM 2024 (44 items) for the imaging pipeline, and DECIDE-AI only if any live clinical evaluation is planned (it is not — state its non-applicability); plus a short pre-registration block (frozen folds, single held-out access, go/no-go rules, wording discipline).

### Cited Findings
- TRIPOD+AI (Collins et al., BMJ 2024;385:e078378): harmonised 27-item checklist superseding TRIPOD 2015, covering regression and ML prediction models; requires reporting discrimination, calibration (with plots), clinical utility, clustering handling (items 12e/23, with pointer to TRIPOD-Cluster for centre-heterogeneity), and full model/code availability for independent evaluation — [BMJ](https://www.bmj.com/content/385/bmj-2023-078378), [EQUATOR](http://equator-network.org/reporting-guidelines/tripod/index.html).
- CLAIM 2024 Update (Tejani et al., Radiology: AI 6(4):e240300): 44 items via 72-expert Delphi; replaces "ground truth" with "reference standard" and "validation" with internal/external testing; items directly load-bearing for this proposal are 19–21 (partitions, disjointness level, intended test size with power/AUC-CI justification) and 28–30 (metrics, uncertainty, robustness/sensitivity analysis) — [RSNA](https://pubs.rsna.org/doi/10.1148/ryai.240300), [PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC11304031); explanation & elaboration (2026) with examples — [RSNA](https://pubs.rsna.org/doi/10.1148/ryai.260835).
- DECIDE-AI (Vasey et al., BMJ 2022;377:e070904 / Nature Medicine 28:924–933, 2022): 27-item checklist specifically for early-stage live clinical evaluation of AI decision-support (proof of utility at small scale, safety, human factors, preparation for larger trials) — [BMJ](https://www.bmj.com/content/377/bmj-2022-070904), [Nature Medicine](https://www.nature.com/articles/s41591-022-01772-9).
- DomainBed/DG literature (via the pathology DG benchmark above) establishes that test-domain (oracle) model selection is invalid as a method; only training-domain or leave-one-domain-out validation are legitimate — [arXiv HTML](https://arxiv.org/html/2409.17063).

### Inferences
- Recommended proposal text (one paragraph + table): "We report under TRIPOD+AI (prediction) and CLAIM 2024 (imaging); DECIDE-AI is out of scope (no live deployment). Pre-registered: frozen 5×3 site-preserved folds; CAMELYON LOCO as primary DG estimate; held-out test accessed once (already spent on V4 — state this); oracle model selection forbidden; E1 go/no-go gate; wording discipline (no 'better/outperforms/significant' without the confirmatory rule)."
- The repo already implements most of this (test-lock tooling, wording module, frozen configs) — the proposal should cite the repo mechanisms as the enforcement layer, which is unusually strong for a student proposal.

### Gaps
- TRIPOD-Cluster specifics (Debray et al., BMJ 2023) for reporting centre-heterogeneity were not verified — check whether the proposal needs its items.
- Whether the venue (course project vs workshop paper) expects a filled checklist appendix vs a statement of adherence is a coordinator decision, not a research finding.

## 6. Leakage pitfalls: FM pretraining overlap, scanner overlap between generator training and evaluation, patient-level splitting

### Takeaway
Phikon-v2's PANCAN-XL pretraining explicitly includes all of TCGA (29,502 slides), so any TCGA evaluation with Phikon-v2 features is pretraining-contaminated by construction; the proposal's scanner-disjointness rule for the generator (G trained on PLISM/SCORPION/canine, evaluated on CAMELYON/TCGA scanners) is the correct and necessary control; all splits must be patient-disjoint (and slides of one specimen in one fold).

### Cited Findings
- Phikon-v2 (Filiot et al., arXiv 2024) was pretrained with DINOv2 on PANCAN-XL: 456M tiles from 58,359 WSIs, whose malignant-tissue sources are TCGA (29,502 slides) and CPTAC (6,193), plus GTEx normal tissue; the authors state they evaluate on external cohorts specifically to avoid data contamination between pretraining and evaluation — [arXiv](https://arxiv.org/abs/2409.09173), [HuggingFace model card](https://huggingface.co/owkin/phikon-v2).
- The 2026 pathology-FM benchmark protocol requires WSI-level splitting and keeps slides of the same specimen in the same fold to avoid leakage — [MDPI](https://www.mdpi.com/2313-433X/12/8/381).
- WILDS 2.0 (Sagawa et al., ICLR 2022) maintains identical labelled train/val/test sets when adding unlabelled data, i.e. leakage control is by strict split discipline even when auxiliary data is introduced — [arXiv](https://arxiv.org/abs/2112.05090).
- CLAIM 2024 item 20 requires stating the exact level at which partitions are disjoint (patient/slide/block) — the reporting hook for the leakage argument — [RSNA](https://pubs.rsna.org/doi/10.1148/ryai.240300).

### Inferences
- Proposal must state plainly: with Phikon-v2 features, TCGA-NSCLC results measure fine-tuning/adaptation quality under pretraining overlap, not out-of-distribution generalisation; the clean DG evidence comes from CAMELYON LOCO with scanners disjoint from G's training scanners. This turns the repo's biggest liability into a documented design feature.
- Three disjointness statements to pre-register: (i) patient-disjoint folds everywhere; (ii) G-training scanners ∩ evaluation scanners = ∅ (list both sets); (iii) no TCGA slide in any "unseen-site" claim when using Phikon-v2 (or restrict FM-dependence E4 claims to relative comparisons with identical leakage for all arms, which cancels the bias for ranking but not for absolute numbers).
- UNI/UNI2/Virchow2 pretraining corpora (proprietary; possible TCGA content) could not be verified this session — for any FM, state the overlap status or mark it unknown; do not assume cleanliness.

### Gaps
- UNI, Virchow2, CONCH, Prov-GigaPath pretraining-overlap status with TCGA/CAMELYON not verified — needed for the E4 FM-dependence discussion; check each model card before writing.
- Whether CONCH's training included TCGA-adjacent data (relevant since HistAug supports CONCH) was not checked.
- The exact scanner lists for PLISM/SCORPION/canine vs CAMELYON17 centres (to assert disjointness concretely) were not extracted — needed for the proposal's leakage table.
