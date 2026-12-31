# Practical datasets, encoders and compute feasibility for a 5-week scanner/stain-robust MIL project

## 1. PLISM dataset (Ochi et al., Sci Data 11:330, 2024): composition, devices, stains, patches, registration, access, size, licence

### Takeaway
PLISM is the richest public paired dataset for this project: 46 human tissue types × 13 H&E conditions × 13 imaging devices (7 WSI scanners + 6 smartphones), with patch-level registration; the WSI-only subset (PLISM-wsi, 91 WSIs, ~311k patches in 3,417 aligned groups) is the directly usable part. It is CC BY 4.0 on figshare plus three Hugging Face mirrors, but the convenient Owkin mirrors are heavy (146 GB tiles / 225 GB .h5). Lung tissue is included only as one TMA core type among 46 (exact lung class unverified); there is no lung-cancer cohort structure.

### Cited Findings
- PLISM consists of 46 human tissue types stained under 13 H&E conditions and captured with 13 imaging devices (7 WSI scanners + 6 smartphones); specimens came from the University of Tokyo Hospital 1955–2018 — [Nature Sci Data paper](https://www.nature.com/articles/s41597-024-03122-5).
- WSI scanners used (7): list in Table 3 of the paper (includes Hamamatsu NanoZoomer S60 as registration reference, Leica Aperio AT2/GT450, Philips, 3DHistech models — exact 7-model roster in Table 3) — [Nature Sci Data paper](https://www.nature.com/articles/s41597-024-03122-5).
- Smartphone set (6 devices) attached via discussion heads to an Olympus BX-53 microscope at 400×; Open Camera (Android) / Camera+2 (iPhone) apps — [Nature Sci Data paper](https://www.nature.com/articles/s41597-024-03122-5).
- 13 H&E conditions derive from 64 screened conditions, selecting min/max H-vs-E vector angle per hematoxylin solvent family plus routine MY stain; 2 conditions used ~24 h hematoxylin exposure (extreme reference, HR/GIV-family) — [Nature Sci Data paper](https://www.nature.com/articles/s41597-024-03122-5).
- Each TMA slide contained 46 different human tissues; tissue-type panel in Fig. 2b includes adenocarcinoma, neuroendocrine carcinoma, SCC, mucinous carcinoma, GIST, liver cancer, EBV-positive gastric cancer, salivary gland, clear cell carcinoma, HCC, dedifferentiated liposarcoma (one tissue lost to detachment) — [Nature Sci Data paper](https://www.nature.com/articles/s41597-024-03122-5).
- PLISM-wsi: 3,417 aligned image groups × 91 WSIs = 310,947 patches of 512×512 px at 0.22–0.26 µm/px (40×); PLISM-sm (WSI+smartphone): 4,454 aligned groups totalling 57,902 images — [Nature Sci Data paper](https://www.nature.com/articles/s41597-024-03122-5).
- Registration: VALIS rigid + non-rigid across WSIs (S60 + Mayer stain as reference); extra OpenCV AKAZE rigid pass for AT2/GT450/P-scanner images; smartphone↔WSI via AKAZE keypoint matching + homography/RANSAC, centre-cropped 512×512; reported TRE ~43 µm between serial sections and ~1.0 µm WSI–smartphone on 325 checked landmarks; misaligned groups manually removed — [Nature Sci Data paper](https://www.nature.com/articles/s41597-024-03122-5).
- Owkin reprocessing: `owkin/plism-dataset-tiles` holds 1,481,298 rows / 146 GB (16,278 tissue tiles per each of 91 slides); `owkin/plism-dataset` holds 91 .h5 files needing 225 GB storage (~10 min download at 32 workers); feature extraction of all 91 slides with a ViT-B takes ~2.5 h + ~10 GB on 16 CPUs + 1×T4-16GB — [plism-dataset-tiles card](https://huggingface.co/datasets/owkin/plism-dataset-tiles), [plism-dataset card](https://huggingface.co/datasets/owkin/plism-dataset).
- Licence: original dataset CC BY 4.0 on figshare+ (doi:10.25452/figshare.plus.c.6773925); all HF mirrors CC BY 4.0 — [Nature paper Data Records](https://www.nature.com/articles/s41597-024-03122-5), [plism-dataset-tiles](https://huggingface.co/datasets/owkin/plism-dataset-tiles).
- ANOVA on PLISM-sm: device type contributed more to hue (947.5 vs 332.7), staining more to saturation/value — i.e. scanner dominates hue shift — [Nature Sci Data paper](https://www.nature.com/articles/s41597-024-03122-5).
- Owkin's Schönpflug et al. stain-reference library derived from PLISM is on Hugging Face, and their WSI-only subset for that work was 310,947 patches / 3,417 aligned groups across 91 stain×scanner combos (they dropped HR/GIV overnight conditions) — [arXiv 2603.12886 HTML](https://arxiv.org/html/2603.12886v1).

### Inferences
- For generator training, PLISM-wsi is the usable subset (TMA cores, no WSI↔phone geometry issues); the 91 "domains" are stain×scanner combos, so scanner-only evaluation should fix stain and vary scanner (7 scanners × 13 stains = 91).
- 146–225 GB mirrors are too heavy for the student's bandwidth; the figshare original (per-stain_device folders) or a stratified subsample (e.g. 2 stains × 5 scanners) is the practical route.

### Gaps
- Whether a specifically lung (normal or NSCLC) TMA core exists among the 46 types: Fig. 2b lists tumour types but I could not verify a lung entry; needs the tissue-list CSV from figshare.
- Exact byte size of the figshare original and the 7-scanner model roster: in Tables 3–4 / file listing, not re-verified here.
- No official train/val/test splits ship with PLISM (it is a robustness tile set, not a task dataset).

## 2. PLISM robustness benchmark (Owkin plism-benchmark, MICCAI 2025)

### Takeaway
The official benchmark (github.com/owkin/plism-benchmark, CC BY 4.0) measures embedding stability — cosine similarity + top-k retrieval across scanner/stain pairs — over 16 extractors; Phikon-v2 ranks near bottom (15/16, leaderboard metric 0.164) while H0-mini is #1 (0.541), which directly supports the proposal's "Phikon-v2 is weak, needs robustification" premise. No pre-extracted features are shipped; you run extraction yourself (~1 h ViT-B on T4).

### Cited Findings
- Official repo: [owkin/plism-benchmark](https://github.com/owkin/plism-benchmark) (MICCAI 2025), docs at [owkin.github.io/plism-benchmark](https://owkin.github.io/plism-benchmark); licence CC BY 4.0; paper [arXiv 2501.16239](https://arxiv.org/html/2501.16239v3).
- Leaderboard metric = mean of 4 medians: cosine similarity (all pairs), top-10 cross-scanner, top-10 cross-staining, top-10 cross-scanner+staining; full table: H0-mini 0.541 (#1), GenBio-PathFM 0.522, CONCH 0.498, H-Optimus-0 0.480, Virchow2 0.464, UNI2-h 0.332, UNI 0.325, Phikon 0.193, Phikon-v2 0.164 (#15), Hibou-L 0.147 (#16) — [benchmark README](https://github.com/owkin/plism-benchmark).
- Phikon-v2's cross-scanner top-10 is only 0.064 vs H0-mini 0.864 — scanner change nearly destroys Phikon-v2 neighbourhood structure — [benchmark README](https://github.com/owkin/plism-benchmark).
- Pipeline: `evaluate` computes cosine + top-k (k = 1,3,5,10) per slide-pair and aggregated; needs features per extractor as (16278, 3+d) .npy with (level,x,y) coords in fixed order; GPU path (cupy) runs on 1×T4-16GB with d=2563, n=8139 in ~1 h; CPU path also supported — [benchmark README](https://github.com/owkin/plism-benchmark).
- Results aggregated independently on [Histoboard plismbench](https://wearewaiv.github.io/histoboard/benchmarks/plism) (16 models, updated Sept 2026).
- Pre-extracted features are NOT provided: "the only requirement is to store your model features inside .../extractor folder" — [benchmark README](https://github.com/owkin/plism-benchmark).

### Inferences
- The benchmark gives the project a ready-made E1-style fidelity/robustness metric (cosine + retrieval) to compare G_ω vs affine/identity baselines on PLISM without new labels.
- Missing Phikon-v2 is conspicuous but convenient: student can submit their own Phikon-v2/Mascaret/Phaet runs as PRs.

### Gaps
- MICCAI 2025 workshop vs main-conference status of the benchmark paper: the repo says MICCAI 2025; I did not verify proceedings track.
- No bag-level/MIL metric in the benchmark — patch-embedding stability only, so E2/E3 still need SCORPION/CAMELYON.

## 3. SCORPION (Ryu et al., Lunit; Zenodo 16517924, 644 MB, CC BY 4.0)

### Takeaway
SCORPION is the ideal E2 set: 480 spatially aligned samples × 5 scanners = 2,400 patches (1024² px, 800 µm), single 644 MB download, CC BY 4.0, with a published consistency protocol (scanner-paired Dice, avg + min over 10 pairs) and SimCons baseline code implied by the paper. Organ/tissue-type breakdown and any official train/test split are unverified — the paper describes 48 slides × 10 regions with no cancer-type labels mentioned.

### Cited Findings
- 480 tissue samples × 5 scanners = 2,400 spatially aligned patches; scanners: Leica Aperio AT2, Leica Aperio GT450, Roche Ventana DP200, 3DHistech P1000, Philips UFS B300 — [Zenodo record](https://zenodo.org/records/16517924), [arXiv 2507.20907](https://arxiv.org/abs/2507.20907).
- Built from 48 H&E slides; ORB + affine registration; 10 regions of 800×800 µm resized to 1024×1024 per slide — [arXiv HTML v2](https://arxiv.org/html/2507.20907v2).
- Download: `SCORPION_dataset.zip`, 644.1 MB, MD5 21e4c586c76a42f3a69b6a5361882a01, open access — [Zenodo record](https://zenodo.org/records/16517924).
- Licence CC BY 4.0; paper accepted at UNSURE 2025 workshop at MICCAI — [Zenodo record](https://zenodo.org/records/16517924), [Lunit publication page](https://www.lunit.io/en/publication/scorpion-addressing-scanner-induced-variability-in-histopathology).
- Metrics: for each of 10 scanner pairs, Dice between predictions on paired patches; report average (overall) and minimum (worst-case) consistency; demonstrated on tissue segmentation (DeepLabV3+/ResNet34: baseline avg 84.89/min 75.63; +SimCons up to ~90.3/85.4 with FDA) — [arXiv HTML v2](https://arxiv.org/html/2507.20907v2).
- SimCons loss: L = supervised + λ·consistency between F(x) and F(SA(x)) (Dice for segmentation, cross-entropy suggested for classification); λ sensitivity studied in §4.3 — [arXiv HTML v2](https://arxiv.org/html/2507.20907v2), [EmergentMind summary](https://www.emergentmind.com/topics/simcons).
- Training labels came from a separate internal HTS set (8,327 patches / 3,399 WSIs, scanned on AT2 + P1000 only); SCORPION itself was used label-free for consistency — [arXiv HTML v2](https://arxiv.org/html/2507.20907v2).

### Inferences
- Matches the proposal's E2 design exactly (pseudo-bags + scanner-paired consistency, unseen-scanner tuning); λ values in the paper (§4.3) can seed the student's λ grid.
- Since SCORPION has 5 scanners and the student's generator trains on PLISM scanners, scanner-disjointness (leakage rule) is checkable: AT2/GT450/P1000 overlap with PLISM's WSI scanners, so E2 should hold out SCORPION-only scanners (DP200, B300) for the "unseen" claim.

### Gaps
- Tissue/organ types and diagnoses of the 48 slides: not stated in abstract/record; needs full-text §2.1 or the zip's metadata. Lung inclusion UNVERIFIED.
- Official code repo for SimCons: not found in this pass (paper has no GitHub link in the abstract page); needs verification.
- No official train/val/test splits or FM-feature releases found.

## 4. Canine cutaneous SCC multi-scanner dataset (Wilm et al., arXiv 2301.04423)

### Takeaway
Small but fully public multi-scanner WSI set: 44 canine SCC cases × 5 scanners = 220 WSIs on Zenodo, with code on GitHub. Useful as a second paired E2 source; canine-only and small, so a supporting rather than primary set.

### Cited Findings
- 44 samples of canine cutaneous SCC digitised with 5 slide scanning systems (220 images): Aperio ScanScope CS2, Hamamatsu NanoZoomer S210 and 2.0-HT, 3DHistech Pannoramic 1000, Aperio GT 450 — [arXiv abs](https://arxiv.org/abs/2301.04423), [GitHub repo](https://github.com/DeepMicroscopy/MultiScanner_SCC).
- Dataset on Zenodo (doi:10.5281/zenodo.7418554) — [Zenodo record](https://zenodo.org/records/7418555), [GitHub repo](https://github.com/DeepMicroscopy/MultiScanner_SCC).
- Conference version: Bildverarbeitung für die Medizin 2023 — [Springer chapter](https://link.springer.com/chapter/10.1007/978-3-658-41657-7_46).

### Inferences
- Same-5-scanner design as SCORPION family (AT2/CS2, GT450, P1000, NanoZoomer) makes cross-dataset scanner-holdout analysis possible.

### Gaps
- Licence and total GB: the Zenodo record page was not successfully fetched in this pass — UNVERIFIED (likely CC BY, needs check).
- Annotation type/availability for MIL use (slide-level vs ROI): UNVERIFIED from the abstract page; the repo's scc_dataset.csv + training/inference scripts suggest labels exist.

## 5. Other paired / multi-scanner datasets 2023–2026

### Takeaway
MIDOG++ (503 cases, 7 tumour types incl. lung, 5 scanners, CC0, ~65 GB) is the largest adjacent multi-domain set but ROI-level for mitosis detection, not slide-level MIL. Mitos-Atypia is a 2014 reference set, not multi-scanner. No "TCGA re-scan" public set was found; several multi-scanner prostate/breast sets exist but are small or gated.

### Cited Findings
- MIDOG++: 503 specimens, 7 tumour types (breast, lung, lymphosarcoma, neuroendocrine, mast cell tumour, melanoma, soft-tissue sarcoma), human + canine, multiple labs/scanners, 11,937 mitotic figures + 14,351 imposters, consensus labels; images ~65 GB via figshare Setup notebook; database licence CC0 — [Sci Data paper collection](https://springernature.figshare.com/collections/MIDOG_A_Comprehensive_Multi-Domain_Dataset_for_Mitotic_Figure_Detection/6615571), [GitHub MIDOGpp](https://github.com/DeepMicroscopy/MIDOGpp), [MIDOG download page](https://midog.deepmicroscopy.org/download-dataset).
- MIDOG 2021 core finding: single-scanner-trained mitosis F1 0.683 → 0.325 cross-scanner — pure scanner shift effect size — [OpenReview MIDL 2021](https://openreview.net/forum?id=OcATYbGIxv4).
- MIDOG 2025 adds atypical-vs-normal mitosis tracks (11,939 MFs) — [arXiv 2606.07368](https://arxiv.org/pdf/2606.07368) (link from [MIDOG 2025 site](https://midog2025.deepmicroscopy.org/)).
- Mitos-Atypia (Roux et al. 2014): the classic mitosis reference set (IP AL/A*STAR tech report), single-scanner era, cited as the predecessor baseline in Wilm's domain-adversarial work — [Wilm et al. references via Scholar](https://scholar.google.com/citations?user=G2V2GhwAAAAJ&hl=de); no multi-scanner claim found.
- Kuritcyn et al. colon multi-scanner set (161 cases, 6 scanners) is NOT publicly available — [PLISM paper Table 1 discussion](https://www.nature.com/articles/s41597-024-03122-5).
- AtlasPatch (2026) preprocessing tool references CAMELYON17 and PANDA (Kaggle prostate) as downloadable cohorts but is a tool, not a new paired dataset — [AtlasPatch preprint](https://arxiv.org/html/2602.03998v1).

### Inferences
- For the student's paired-generator training, PLISM + SCORPION + canine-SCC suffice; MIDOG++ is best used as an auxiliary domain-shift sanity check (mitosis ROI task), not for MIL bags.
- "TCGA re-scans" as a named public dataset: no evidence found — treat as unavailable.

### Gaps
- A dedicated multi-scanner prostate/breast WSI set with slide-level labels and open access (beyond PANDA-Kaggle single-source and CAMELYON): not systematically surveyed — needs a follow-up pass.
- AtlasPatch paper (arXiv 2607-era numbering 2602.03998): accessibility of its released weights needs the HF token note; not central.

## 6. CAMELYON16/17: size, licence, scanners, leave-one-centre-out protocol, pre-extracted FM features

### Takeaway
CAMELYON16+17 = 1,399 WSIs / 2.95 TB, CC0, open after registration — too large to download on the student's budget, but it is the standard leave-one-centre-out MIL benchmark (5 centres, 3 scanner types). No official pre-extracted FM-feature release was found; features must be extracted locally (or avoided by using pre-computed community sets, all unverified). This makes CAMELYON an E3 candidate only if features can be obtained without the 2.95 TB download.

### Cited Findings
- Combined: 399 (C16) + 1,000 (C17) = 1,399 WSIs, 2.95 TB total; CC0 licence; access after registration via CAMELYON17 site; snapshots + ASAP code on GigaDB — [GigaScience data note (PMC)](https://pmc.ncbi.nlm.nih.gov/articles/PMC6007545/).
- C16: RUMC 249 (3DHistech Pannoramic Flash II 250) + UMCU 150 (Hamamatsu NanoZoomer-XR C12000-01); C17 adds CWZ, RST (same 3DHistech), LPON (Philips Ultrafast); 5 centres total, 3 scanner types — [GigaScience data note (PMC)](https://pmc.ncbi.nlm.nih.gov/articles/PMC6007545/).
- C16 standalone ≈ 700 GB (Kaiko EVA card) / ~500–800 GB quotes; TIFF tiled bigTIFF JPEG, 0.23–0.25 µm/px — [EVA Camelyon16 card](https://kaiko-ai.github.io/eva/main/datasets/camelyon16).
- Leave-one-centre-out is the established protocol: PLISM paper itself evaluates 10 train/test centre combinations on CAMELYON17 — [Nature Sci Data paper](https://www.nature.com/articles/s41597-024-03122-5).
- TRIDENT (Mahmood lab) supports 33 patch encoders (UNI, CONCHv1.5, Virchow, Prov-GigaPath, H-Optimus-0…) and is the standard local extraction route (needs gated access + GPU), but ships no CAMELYON features — [TRIDENT GitHub](https://github.com/mahmoodlab/TRIDENT), [TRIDENT paper](https://arxiv.org/html/2502.06750v1).
- Patho-Bench (MahmoodLab, 100+ curated tasks, HF dataset `MahmoodLab/patho-bench`) curates tasks/splits rather than shipping FM features; HEST-Benchmark downloads patches automatically but loads encoders via TRIDENT-gated weights — [TRIDENT paper](https://arxiv.org/html/2502.06750v1), [HEST-Bench docs](https://hest.readthedocs.io/en/latest/tutorials/4-Running-HEST-Benchmark.html).
- THUNDER benchmark CLI downloads datasets + models (accept-terms-per-model flow) — [THUNDER site](https://mics-lab.github.io/thunder/).

### Inferences
- Realistic E3 for 5 weeks: C16 training split only (270 slides) is still ~500 GB — infeasible; prefer (a) community pre-extracted features if verified, else (b) TCGA-NSCLC site-held-out (already in hand) as E3, CAMELYON as cited protocol only.

### Gaps
- Existence of a public pre-extracted FM-feature set for CAMELYON (Phikon-v2/UNI/CONCH on Hugging Face, "Patho-Bench" features, HEST, Mahmood lab): NOT verified — no feature files found; needs a targeted HF-dataset search.
- Exact per-centre scanner×stain confound table for C17 and the canonical LOCO split indices: in the data note Tables 3–5 but not re-extracted here.

## 7. TCGA-NSCLC as site-shift testbed; Howard 2021; CPTAC-LUAD/LSCC access

### Takeaway
Howard et al. (Nat Commun 12:4423, 2021) is the foundational citation: site predictable from tiles despite stain normalisation, and 35.7% of "predictable" clinical features vanish under site-preserved CV. The student's site-preserved 5×3 CV design directly implements Howard's remedy. CPTAC-LUAD (243 pathology subjects, ~431 GB SVS) and CPTAC-LSCC are open-access external lung cohorts (CC BY 4.0/3.0) — usable but heavy; a small CPTACHeld-out slice is the realistic option.

### Cited Findings
- Howard et al.: >3,000 patients, 6 cancer subtypes; site predictable by Xception-CNN despite colour normalisation/augmentation; site-preserved validation drops mean AUROC by 0.069; 20/58 predictable features undetectable after correction; ancestry AUROC 0.798→0.507 — [Nature Communications](https://www.nature.com/articles/s41467-021-24698-1) ([PubMed](https://pubmed.ncbi.nlm.nih.gov/pubmed/34285218)).
- PreservedSiteCV quadratic-programming splitter code (fmhoward/PreservedSiteCV) — [GitHub](https://github.com/fmhoward/PreservedSiteCV).
- Confirmatory: TCGA site predictable from features across 6 cancers (Dehkharghanian et al., Diagn Pathol 2023) — [PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC10189924).
- CPTAC-LUAD: 244 subjects (243 with pathology, 1,137 SVS slides, ~431 GB SVS + radiology = 476.82 GB collection); open download (Aspera/IDC), licence CC BY 4.0 (v13; earlier v10 CC BY 3.0) — [TCIA collection](https://www.cancerimagingarchive.net/collection/CPTAC-LUAD).
- CPTAC-LSCC: 212 subjects; pathology SVS ~414 GB; CC BY 3.0 — [TCIA wiki](https://wiki.cancerimagingarchive.net/pages/viewpage.action?pageId=133070907).
- Both cohorts link to PDC/GDC proteogenomics by patient ID — [TCIA CPTAC-LUAD](https://www.cancerimagingarchive.net/collection/CPTAC-LUAD).

### Inferences
- Student's existing 150-slide multi-institution TCGA-NSCLC cohort + site-preserved CV already follows the Howard prescription; a CPTAC external check (e.g. 20–30 slides) is the credible "unseen laboratory" E3 without TB downloads.
- TCGA slides overlap Phikon-v2 pretraining (PANCAN-XL incl. ~29.5k TCGA slides) — contamination caveat for any TCGA-side numbers; CPTAC also in pretraining ( CPTAC 6,193 WSIs per card) — see §8.

### Gaps
- Number of tissue-source sites for TCGA-LUAD/LUSC specifically and known LUAD-vs-LUSC site-label confounding statistics: not extracted (Howard reports pan-cancer; site tables by cancer type need the paper's supplement).
- Papers doing site-held-out TCGA-lung splits besides Howard: not surveyed.

## 8. Encoders: Phikon-v2, open alternatives, gated models, Mascaret/Phaet

### Takeaway
Phikon-v2 (ViT-L/16, 307M, 1024-d, 224 px, non-commercial, NOT gated) is the only zero-friction option and is already the student's encoder. Best-effort ranking from independent 2026 reviews: H-Optimus-0 is the single open Apache-2.0 (gated) alternative; Hibou-B/L Apache-2.0 (click-through); Kaiko/Midnight family non-commercial; UNI/UNI2-h/CONCH/Virchow2/H-Optimus-1 all CC-BY-NC-ND-4.0 gated with institutional-email approval. Mascaret (robust Midnight-12k) and Phaet (robust Phikon-v2) are released (mid-2026) but GATED (ORCID + terms) — Phaet is the natural E4 "robustified FM" if access lands in time.

### Cited Findings
- Phikon-v2: ViT-L/16 via DINOv2, 303–307M params, 1024-d CLS, 224×224 input at ~0.5 µm/px (20×); pretrained on PANCAN-XL (456–460M tiles, ~55–60k public slides: TCGA/CPTAC/GTEx/TCIA); licence Owkin non-commercial, NOT gated — [HF card](https://huggingface.co/owkin/phikon-v2), [arXiv 2409.09173](https://arxiv.org/html/2409.09173), [LazySlide model zoo](https://lazyslide.readthedocs.io/en/v0.10.0/avail_models.html), [raw2features registry](https://github.com/CraigMyles/raw2features/blob/main/docs/MODELS.md).
- Plismbench ranking puts Phikon-v2 15/16 (0.164) vs H0-mini #1 (0.541) — [benchmark README](https://github.com/owkin/plism-benchmark); PathoROB Robustness Index for Phikon-v2 ~0.47→0.81 after fine-tuning (+72%) — [arXiv 2607.22861](https://arxiv.org/abs/2607.20907).
- Licence/access snapshot (checked 17 Sept 2026): H-Optimus-0 Apache-2.0 gated; H-Optimus-1/H0-mini CC-BY-NC-ND-4.0 gated manual approval; UNI/UNI2-h/CONCH/Virchow2 CC-BY-NC-ND-4.0 gated institutional email; Prov-GigaPath Apache-2.0 gated; Phikon-v2 Owkin-NC not gated — [Panahi review](https://panahiai.ir/en/blog/choosing-pathology-foundation-model), [Bioptimus docs](https://www.bioptimus.com/h-optimus), [HF H-Optimus-1 access](http://docs.bioptimus.com/deployment/platforms/hugging-face).
- H-Optimus-0: 1.1B ViT-g/14, 500k+ slides, Apache 2.0 — [Bioptimus](https://www.bioptimus.com/h-optimus); H-Optimus-1: 1M+ slides/800k patients, CC-BY-NC-ND-4.0 — [Bioptimus](https://www.bioptimus.com/h-optimus).
- Hibou-B (ViT-B/14, 86M) / Hibou-L (ViT-L/14, 307M), DINOv2, Apache-2.0, HF click-through — [histai/hibou GitHub](https://github.com/histai/hibou), [THUNDER model table](https://mics-lab.github.io/thunder/).
- CONCH: vision ViT-B/16 90M + text encoder, 1.17M image–caption pairs — [Panahi review](https://panahiai.ir/en/blog/choosing-pathology-foundation-model); CONCHv1.5 768-d — [TRIDENT](https://github.com/mahmoodlab/TRIDENT).
- UNI2-h: ViT-H/14 681M, 1536-d, 350k slides MGB, CC-BY-NC-ND-4.0 gated — [model card mirror](https://www.modelscope.cn/models/czxxkj/UNI2-h), [TRIDENT](https://github.com/mahmoodlab/TRIDENT).
- Mascaret = robustified Midnight-12k (ViT-G/14, 1.1B), Phaet = robustified Phikon-v2; recipe: +23% mean PathoROB RI (0.72→0.87), +43% cross-benchmark; released 29 July 2026 at huggingface.co/wearewaiv — gated (terms + ORCID, commercial via fm-license@wearewaiv.com) — [arXiv 2607.22861](https://arxiv.org/abs/2607.22861), [Waiv blog](https://waiv.com/blog/meet-phaet-and-mascaret-two-pathology-foundation-models-built-to-generalize-across-labs), [HF mascaret](https://huggingface.co/wearewaiv/mascaret).

### Inferences
- E4 (FM dependence) without new access: Phikon-v2 (weak) vs H-Optimus-0 or Hibou-L (open, apply now) vs Phaet (request now, may land mid-project). UNI2/Virchow2 comparisons require institutional approval with uncertain latency — deprioritise for 5 weeks.
- All TCGA/CPTAC-pretrained encoders carry pretraining-test overlap on lung cohorts; state this as a limitation.

### Gaps
- Kaiko (DINO S/B/L, Midnight-12k) and CONCH v1.5 exact licence/access state: not individually re-verified (Kaiko NC per raw2features; CONCH v1.5 gated NC per THUNDER list).
- Mascaret/Phaet input size, dim, and checkpoint weight size: not extracted (assumed same as base: Midnight-12k 1.1B ViT-G; Phaet 307M ViT-L) — check HF file pages before download planning.
- Whether gated-model approval works with a student (non-institutional) email: process risk, unverified.

## 9. Compute feasibility (4 GB local GPU / Kaggle T4) and HistAug

### Takeaway
Feature extraction for the paired sets is feasible on a Kaggle T4 (precedent: 91 PLISM slides ViT-B in ~2.5 h/10 GB; the student already extracted Phikon-v2 for 150 TCGA slides on T4×2 within ~30 GPU-h/week). SCORPION (2,400 patches) and a PLISM subset extract in minutes-to-an-hour; MIL + generator training on cached 1024-d features fits a 4 GB GPU. HistAug (MICS-Lab/HistAug, ICCV 2025, CC-BY-4.0 code) is public with pretrained latent-augmentation generators (incl. CONCH v1.5; Phikon-v2 coverage unverified) and processes up to ~200k patches in parallel on a V100 — usable as the strong baseline and architectural template for G_ω.

### Cited Findings
- Owkin reference costs: full 91-slide PLISM feature extraction with ViT-B on 16 CPUs + 1×T4-16GB ≈ 1.5–2.5 h and ~10 GB; evaluate step on T4 with d=2563, n=8139 ≈ 1 h — [plism-dataset card](https://huggingface.co/datasets/owkin/plism-dataset), [benchmark README](https://github.com/owkin/plism-benchmark).
- Student precedent: Phikon-v2 features for 150 TCGA-NSCLC slides extracted on Kaggle (T4×2, ~30 GPU-h/week/account) — context file §"Project constraints" (local, no link).
- Phikon-v2 inference size: 303–307M params ViT-L; FP16 weights ~0.6 GB; per-patch 224² — [HF card](https://huggingface.co/owkin/phikon-v2), [LazySlide zoo](https://lazyslide.readthedocs.io/en/v0.10.0/avail_models.html).
- HistAug: ICCV 2025, code at [MICS-Lab/HistAug](https://github.com/MICS-Lab/HistAug) (CC-BY-4.0), paper [arXiv 2508.14588](https://arxiv.org/abs/2508.14588); lightweight cross-attention transformer over chunked embeddings conditioned on augmentation parameters; 1M patches < 10 s; WSI-wise (uniform) conditioning beats instance-wise for MIL; pretrained generators on HF (e.g. `sofieneb/histaug-conch_v15`); reported reconstruction cosine ~81–93% depending on FM (CONCH 93.0, CONCHv1.5 91.9, Virchow2 90.5, H-Optimus-1 81.7, UNI 80.9) — [HistAug README](https://github.com/MICS-Lab/HistAug/blob/master/HistAug/README.md), [ICCV paper](https://openaccess.thecvf.com/content/ICCV2025/html/Boutaj_Controllable_Latent_Space_Augmentation_for_Digital_Pathology_ICCV_2025_paper.html).
- HistAug generators trained at 10× generalise to 20× — [ICCV supplementary](https://openaccess.thecvf.com/content/ICCV2025/supplemental/Boutaj_Controllable_Latent_Space_ICCV_2025_supplemental.pdf).
- HEST-Benchmark practical note: gated FMs need `huggingface-cli login` + per-model approval; TRIDENT auto-loads approved encoders — [HEST-Bench docs](https://hest.readthedocs.io/en/latest/tutorials/4-Running-HEST-Benchmark.html).

### Inferences
- Budget estimate for the student's E1: SCORPION 2,400 + PLISM-subset ~5–10k patches → Phikon-v2 extraction < 30 min on T4 (fp16, batch 64–128); generator + MIL training on frozen features fits 4 GB local GPU (few-M-param transformers on ≤20k×1024 matrices).
- If HistAug ships a Phikon-v2 generator, E1 gains a published "learned augmentation" baseline for free; otherwise training a HistAug-style generator on the paired data IS the student's G_ω (same architecture family).
- Full-PLISM (1.48M tiles) extraction is unnecessary; a scanner-balanced subset (e.g. 5 scanners × 2 stains × 500 groups ≈ 5k patches) preserves the paired structure at <1% cost.

### Gaps
- Whether a pretrained HistAug generator for Phikon-v2 (the student's FM) exists on HF: UNVERIFIED (only conch_v15 confirmed in the README snippet).
- Kaggle T4 availability/quotas as of Nov 2026 and 4 GB-GPU batch limits for ViT-L fp16: estimated from precedent, not measured.
- Phaet (robust Phikon-v2, 307M) would cost the same as Phikon-v2 to run, but access latency is the gating risk.
