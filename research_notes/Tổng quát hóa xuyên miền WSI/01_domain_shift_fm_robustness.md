# Domain shift & FM robustness in computational pathology — verification notes

## Verification of proposal references [1]–[6], [11], [26], [27]

### Takeaway
Core motivation chain is confirmed: Howard 2021 site signatures (incl. lung), batch effects surviving stain normalisation, FMs organising by centre, scanner shifts breaking calibration even when AUC holds, and fine-tuning raising PathoROB RI 0.72→0.87 with +43% aggregate performance. Two corrections needed: (a) "Robustness Index" names two different formulas (de Jong vs PathoROB); (b) the exact CAMELYON16 ">97% after stain normalisation" figure was not locatable — verify in full text.

### Cited Findings
- Howard et al., Nat Commun 12:4423 (2021): site predictable with mean one-vs-rest AUROC 0.964 (TCGA-LUSC, n=463) to 0.998 (TCGA-KIRC, n=508); stain normalisation/augmentation only reduced site AUROC to >0.850 for all cancers; 51/56 predictable features (91.1%) declined under preserved-site CV (mean AUROC drop 0.069), 20 (35.7%) became undetectable — [Nature](https://www.nature.com/articles/s41467-021-24698-1) ✅ proposal [1] CONFIRMED (venue/year/article number all match).
- Kömen et al., "Do Histopathological Foundation Models Eliminate Batch Effects?", AIM-FM Workshop @ NeurIPS 2024 (arXiv:2411.05489): FM embeddings retain hospital signatures that survive stain normalisation, dominate feature-space distances and appear across principal components — [arXiv](https://arxiv.org/abs/2411.05489) ✅ proposal [3] paper CONFIRMED; ⚠️ the proposal's attached numbers ("site predictable 88–98%", ">97% linear probe on CAMELYON16 after stain normalisation") do NOT appear on this abstract page — the 88–98% figure appears in the PathoROB paper below instead. Mark numbers UNVERIFIED pending full-text check.
- de Jong, Marcus & Teuwen, arXiv:2501.18055 (Jan 2025): 10 public FMs on TCGA-2k (5 cancer types × 5 centres, 2000 patches); exact RI definition R_k = Σ same-biological-class neighbours / Σ same-centre neighbours (k=50, cosine); RI=1 parity, expected range 1/4–4 on their set; only Virchow2 >1 (1.2); Phikon-v2 0.74 < Phikon 0.84; centre classification up to 0.993 (Phikon-v2, logistic) — [arXiv](https://arxiv.org/abs/2501.18055) ✅ proposal [4] CONFIRMED.
- Kömen et al., PathoROB, arXiv:2507.17845 → published Nat Commun 2026-06-11 (proposal "[2] Nat Commun 2026" CONFIRMED): 20 FMs; RI (different formula, see metrics) 0.446–0.861 averaged over datasets; centre predictable at 88–98% mean accuracy; Virchow2 + Atlas only Pareto-optimal (accuracy vs RI); pretraining-slide-count vs RI ρ=0.692; RI vs downstream average-performance-drop ρ=0.904 (ID)/0.798 (OOD); 94% of RUMC normal patches misclassified as tumour under full spurious correlation for Phikon-v2 (worst) vs 28% for Atlas/Virchow2 — [Nature](https://www.nature.com/articles/s41467-026-73923-2) / [arXiv](https://arxiv.org/abs/2507.17845) ✅ proposal "robustness deficits in all 20 FMs" CONFIRMED.
- Thiringer et al., arXiv:2601.04163 (Jan 2026): 14 PFMs on 384 breast WSIs × 5 scanners with biology/lab confounders isolated; scanner variability encoded in embeddings, AUC stable but calibration systematically biased; robustness not a function of data scale, size or recency; vision-language models most robust but weaker downstream — [arXiv](https://arxiv.org/abs/2601.04163) ✅ proposal [5] CONFIRMED.
- Filiot et al., arXiv:2607.22861 (Jul 2026): fine-tuning recipe on 10 FMs raises mean PathoROB RI by 23% (0.72→0.87) and aggregate Patho-Bench+HEST+THUNDER performance by 43%; largest gains +72% robustness (Phikon-v2) and +76% performance (Midnight-12k); released Phikon-v2→"Phaet", Midnight-12k→"Mascaret" — [arXiv](https://arxiv.org/abs/2607.22861) ✅ proposal [6] numbers CONFIRMED verbatim; ⚠️ "scanner shift near-linear in feature space on PLISM" NOT in abstract — UNVERIFIED, needs full-text check.
- Schönpflug et al., arXiv:2603.12886 (Mar 2026): 3-step H&E-stain robustness protocol (reference conditions → characterise test stain → simulate); reference library built on PLISM; 306 MSI models (300 ABMIL on TCGA-COAD/READ with UNI2-h, H-Optimus-1, Virchow2 + 6 public) on SurGen CRC (n=738): AUC 0.769–0.911 across 4 simulated stains, robustness (min–max AUC range) 0.007–0.079, weak inverse performance–robustness correlation r=−0.22 — [arXiv](https://arxiv.org/abs/2603.12886) ✅ proposal [11] CONFIRMED.
- Sharma & Tapadiya, arXiv:2608.25148 (Aug 2026, HemaRAI 2026 oral / MICCAI 2026 satellite LNCS): 15 frozen encoders, WBC single-cell; in-domain linear macro-F1 0.98–0.997 but cross-dataset drops 34–72% with rank re-ordering (DinoBloom-L 1st→10th on MLL23); 1-NN more rank-stable than linear head (median ρ 0.65 vs 0.45); ECE 0.004 in-domain → 0.35 off-domain, source temperature scaling fails to transfer; Class-Balanced Re-standardization helps under prior shift — [arXiv](https://arxiv.org/abs/2608.25148) ✅ proposal [26] CONFIRMED (note: adjacent WBC domain, supports calibration-collapse argument, not WSI scanners directly).
- Zamanitajeddin et al., arXiv:2409.17063 (v2 Nov 2025): 30 DG algorithms × 3 CPath tasks, 7,560 CV runs; self-supervised learning and stain augmentation consistently best; new HISTOPANTUM pan-cancer tumour-detection set — [arXiv](https://arxiv.org/abs/2409.17063) ✅ proposal [27] ("stain augmentation/SSL best") CONFIRMED at abstract level.

### Inferences
- The proposal's "88–98%" figure most likely comes from the PathoROB Nat Commun paper, not Kömen 2411.05489 — reassign the citation.
- Filiot's +72% max gain on Phikon-v2 corroborates "Phikon-v2 weak" (lowest baseline) without needing the full table.

### Gaps
- Exact ">97% linear probe on CAMELYON16 after stain normalisation" number not found in any abstract — needs Kömen 2411.05489 full text.
- "Scanner shift near-linear translation on PLISM" needs Filiot full text (possibly in PLISM-benchmark repo analysis instead).
- Refs [10] PLISM stats, [12] canine set, [13]–[25] downstream/DG methods (HistAug, AugDiff, MixUp-MIL, FEATMAP, EXPOSE, M. Zhang, StructMIL, CATE, FLEX, IBMIL, CaMIL, Le et al.) not opened; SCORPION Zenodo DOI 10.5281/zenodo.16517924 not verified (paper confirmed at [arXiv](https://arxiv.org/abs/2507.20907): 480 samples × 5 scanners = 2,400 aligned patches + SimCons consistency-loss framework, UNSURE 2025 @ MICCAI).

## How robust is Phikon-v2 (Owkin)?

### Takeaway
Phikon-v2 is consistently among the least robust FMs tested, while UNI2 and especially Virchow2 rank near the top — the proposal's "Phikon-v2 weak, UNI2/Virchow2 strong" is confirmed by three independent benchmarks.

### Cited Findings
- Phikon-v2 = ViT-L/16 DINOv2, PANCAN-XL: 456M tiles from ~60k WSIs incl. 29,502 TCGA + 6,193 CPTAC + 13,302 GTEx; Owkin non-commercial licence; card states evaluation used external cohorts "to avoid any data contamination" — [model card](https://huggingface.co/owkin/phikon-v2) (paper [arXiv:2409.09173](https://arxiv.org/abs/2409.09173)).
- de Jong TCGA-2k: Phikon-v2 RI 0.74 (worse than Phikon v1 0.84), centre accuracy 0.993 — the highest centre-predictability of all 10 models — [arXiv](https://arxiv.org/abs/2501.18055).
- PathoROB: Phikon/Phikon-v2 named among low-robustness TCGA-trained models; Phikon-v2 worst-case 94% normal→tumour error under spurious correlation; UNI2-h among stable models (−1.61 to −2.76% ID drop group), Virchow2/Atlas Pareto-optimal — [Nature](https://www.nature.com/articles/s41467-026-73923-2).
- Filiot fine-tuning: Phikon-v2 gained most robustness (+72%) — consistent with lowest starting point — [arXiv](https://arxiv.org/abs/2607.22861).
- Zamanitajeddin v2 (Nov 2025) incorporates pretrained FMs ("recent advances like pretrained foundation models") — [arXiv](https://arxiv.org/abs/2409.17063); exact FM ranking table needs full text.

### Inferences
- Because ~half of PANCAN-XL is TCGA, any in-TCGA evaluation of Phikon-v2 risks pretraining-test contamination inflating accuracy; the student's TCGA-NSCLC protocol should report this explicitly and lean on the site-disjoint held-out test plus external cohorts.

### Gaps
- Owkin `plism-benchmark` GitHub repo (embedding cosine-similarity / top-k retrieval metrics) not opened — metric definitions for the proposal's E1 need direct fetch.
- Head-to-head Phikon-v2 vs H-optimus/CONCH/Prov-GigaPath numbers need benchmark full texts.

## TCGA-lung site signatures & TCGA-pretraining inflation

### Takeaway
TCGA lung specifically shows site signatures strong enough to fabricate biomarker signal (ALK fusion becomes undetectable under preserved-site CV), directly justifying the student's site-preserved CV design.

### Cited Findings
- Howard 2021 lung results: site OVR AUROC 0.964 (LUSC); stage AUROC fell LUSC 0.537→0.466, LUAD 0.599→0.521; PFS LUSC 0.589→0.485; ALK-fusion detection collapsed to chance (LUSC 0.678→0.404, LUAD 0.637→0.417); ancestry LUSC 0.789→0.504 — [Nature](https://www.nature.com/articles/s41467-021-24698-1).
- PANCAN-XL/TCGA overlap documented on the official card — [model card](https://huggingface.co/owkin/phikon-v2).

### Inferences
- LUAD-vs-LUSC subtyping has a genuine histologic basis (Howard: histologic features least perturbed), so the student's CV 0.842 is plausibly real signal — but the site-preserved/site-disjoint design is exactly the right guard, and any comparison of TCGA-pretrained vs other FMs on TCGA data must carry a contamination caveat.

### Gaps
- No lung-specific FM-robustness study found (Thiringer used breast; PathoROB TCGA split is pan-cancer) — lung-only FM site-predictability is an open slot the student's own data could fill.

## Robustness metrics — exact definitions

### Takeaway
Two same-named "Robustness Index" metrics exist with different formulas — the proposal must disambiguate them. Inc/Agr (Henriksen), CoV (ScanGen) and PLISM embedding metrics were not verifiable from abstracts.

### Cited Findings
- de Jong RI: R_k = Σ_i Σ_j 1(y_j=y_i) / Σ_i Σ_j 1(c_j=c_i), k=50 nearest neighbours, cosine distance; RI=1 means biological and centre information equally strong; range 1/4–4 on TCGA-2k — [arXiv](https://arxiv.org/abs/2501.18055) ✅ proposal formula CONFIRMED.
- PathoROB RI: R = |SO| / (|SO|+|OS|), SO = same-biological/other-centre neighbours, OS = other-biological/same-centre neighbours; range 0–1; different metric from de Jong's despite the shared name — [Nature](https://www.nature.com/articles/s41467-026-73923-2) ⚠️ proposal must state which RI each number uses (de Jong numbers ~0.7–1.2; PathoROB numbers 0.446–0.861; Filiot 0.72→0.87 is the PathoROB RI).
- PathoROB also defines confounder-insensitivity and Average Performance Drop (APD) over a Cramér's-V spurious-correlation sweep; RI–APD correlation ρ=0.904 ID / 0.798 OOD — [Nature](https://www.nature.com/articles/s41467-026-73923-2).
- Schönpflug robustness = min–max AUC range across 4 simulated staining conditions — [arXiv](https://arxiv.org/abs/2603.12886).
- ECE usage precedent (0.004 in-domain → 0.35 off-domain) supports the proposal's calibration metric — [arXiv](https://arxiv.org/abs/2608.25148).
- ScanGen (Carloni et al., MedAGI 2025 @ MICCAI oral, EGFR-from-lung-WSI MIL with contrastive ScanGen loss; scanner-bias benchmark + mitigation) paper CONFIRMED — [arXiv](https://arxiv.org/abs/2507.22092); ⚠️ CoV definition NOT in abstract.
- Henriksen et al. (arXiv:2602.22347, v2 May 2026; 27,042 WSIs / 6,155 patients / 8 FMs; robustness losses improve robustness AND accuracy without FM retraining) CONFIRMED — [arXiv](https://arxiv.org/abs/2602.22347); ⚠️ Inc/Agr exact formulas and "c-index − 0.627·Inc" selection rule NOT in abstract.

### Inferences
- The proposal's E2/E3 metrics (Inc, AttAg=1−mean-JS, ECE) are well-precedented in kind, but each needs a full-text-sourced definition before the December presentation.

### Gaps
- Exact Inc/Agr (Henriksen full text), CoV (ScanGen full text), PLISM-benchmark embedding metrics (repo fetch), and SCORPION SimCons consistency-loss formula (full text) all outstanding.

## Papers to add (2025–2026)

### Takeaway
The proposal's backbone is current, but the Nat Commun PathoROB version, the hematology calibration audit, and the stain-robustness protocol should be cited as first-class references; the DG benchmark's 2025 revision should replace the 2024 reading.

### Cited Findings
- PathoROB journal version (Nat Commun, Jun 2026) supersedes the preprint for citation — [Nature](https://www.nature.com/articles/s41467-026-73923-2).
- Thiringer scanner-shift + calibration study (Jan 2026) is the most direct "AUC stable but calibration fails" evidence — [arXiv](https://arxiv.org/abs/2601.04163).
- Schönpflug stain-robustness protocol with PLISM reference library + 306-model MSI evaluation (Mar 2026) operationalises the proposal's stain arm — [arXiv](https://arxiv.org/abs/2603.12886).
- Sharma & Tapadiya hematology audit (Aug 2026): rank instability, 1-NN vs linear-probe transfer (ρ 0.65 vs 0.45), ECE collapse, CBR adaptation — [arXiv](https://arxiv.org/abs/2608.25148).
- Zamanitajeddin v2 (Nov 2025) with FM-aware DG results — [arXiv](https://arxiv.org/abs/2409.17063).
- Henriksen v2 (May 2026) downstream-consistency-loss precedent at scale — [arXiv](https://arxiv.org/abs/2602.22347).

### Inferences
- None beyond the takeaway; all items above are abstract-verified.

### Gaps
- Could not browse (search backend failures) for any further 2025–2026 FM-robustness papers (e.g. HistAug arXiv:2508.14588 uptake, EXPOSE arXiv:2608.28191, Le et al. arXiv:2607.04755) — a follow-up pass with working search should check these plus any Virchow2/Atlas robustness follow-ups from H2 2026.
