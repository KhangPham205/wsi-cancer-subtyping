# Citation verification for the cross-domain WSI proposal

Verification pass 2026-11-26. Method: web search backend was down, so all checks were done by direct fetches — arXiv abs/HTML pages, the arXiv API, Nature/bioRxiv publisher pages, OpenAlex, and official GitHub READMEs. Every link below was opened. Verdict scale: confirmed / corrected / not found. Earlier notes 01–05 in this folder were skimmed first; their open "Gaps" (Inc/Agr formulas, CoV formula, the >97% number, Filiot near-linear sentence, PanNormal/FEATMAP/LSA/ASMIL venues, classic-DOI links) are closed here unless marked otherwise.

## Item 1 — CATE venue and arXiv id

### Takeaway
CATE is NeurIPS 2024 (not a workshop, not another venue) and its arXiv id is 2411.09894. The proposal's "[21] CATE NeurIPS 2024" citation is correct as written.

### Cited Findings
- The paper is "Free Lunch in Pathology Foundation Model: Task-specific Model Adaptation with Concept-Guided Feature Enhancement", by Yanyan Huang, Weiqin Zhao, Yihang Chen, Yu Fu, Lequan Yu, arXiv:2411.09894, submitted 15 Nov 2024 — [arXiv](https://arxiv.org/abs/2411.09894).
- The authors' official repo states "[NeurIPS'24]" and gives the citation as `@inproceedings{huang2024free, ... booktitle={The Thirty-eighth Annual Conference on Neural Information Processing Systems}, year={2024}, url={https://openreview.net/forum?id=dwYekpbmYG}}` — [GitHub](https://github.com/HKU-MedAI/CATE).
- Content match: concept anchors from a pathology vision-language model plus a Concept-guided Information Bottleneck and a Concept-Feature Interference module, MIL gains, code at HKU-MedAI/CATE — [arXiv](https://arxiv.org/abs/2411.09894).

### Inferences
- None needed; verdict: **confirmed**.

### Gaps
- None.

## Item 2 — FLEX venue, DOI, article number

### Takeaway
FLEX is Nature Communications 2025, volume 16, Article 11485, DOI 10.1038/s41467-025-66300-y, published 12 December 2025. The proposal's "[22] Huang et al. FLEX Nat Commun 16:11485 2025" is exactly correct.

### Cited Findings
- The DOI resolves to "Knowledge-guided adaptation of pathology foundation models effectively improves cross-domain generalization and demographic fairness", Yanyan Huang et al., *Nature Communications* volume 16, Article number 11485 (2025), published 12 December 2025 — [Nature](https://www.nature.com/articles/s41467-025-66300-y).
- FLEX = "Feature-Level Enhancement for Cross-domain generalization": task-specific information bottleneck guided by visual and textual domain knowledge; 16 tasks over TCGA/CPTAC/NFH; SP-MCCV plus zero-shot external validation; ABMIL downstream — [Nature](https://www.nature.com/articles/s41467-025-66300-y).

### Inferences
- Note for the proposal: FLEX and CATE share four authors (Y. Huang, Zhao, Y. Chen, Yu) — cite them as sister works from the same group, and note FLEX builds on CONCH/PathGen-CLIP/QuiltNet VLMs, so its "textual concepts free of site signature" argument does not transfer to a vision-only Phikon-v2 setup without modification.

### Gaps
- None.

## Item 3 — The ">97% linear probe on CAMELYON16 after stain normalisation" claim

### Takeaway
The number comes from Kömen et al. arXiv:2411.05489 ("Do Histopathological Foundation Models Eliminate Batch Effects?", AIM-FM Workshop @ NeurIPS 2024), full text §4.1: after Reinhard and Macenko normalisation, linear-probe site prediction is still "over 80% in TCGA-LUSC-5 and over 97% in CAMELYON16 for most foundation models". Verdict: **confirmed with a correction** — say "over 97% for most FMs", not all, and name the workshop venue, not main-track NeurIPS.

### Cited Findings
- Venue: "Accepted to AIM-FM Workshop @ NeurIPS'24", arXiv:2411.05489, 8 Nov 2024 — [arXiv](https://arxiv.org/abs/2411.05489).
- "An almost perfect classification was achieved via LP on CAMELYON16, and over 90% accuracy for most foundation models on TCGA-LUSC-5" (raw features); "The stain normalization methods reduced the TSS prediction accuracy across all models, classifiers, and datasets. However, the LP accuracies were still over 80% in TCGA-LUSC-5 and over 97% in CAMELYON16 for most foundation models" — [full text](https://arxiv.org/html/2411.05489v1).
- The same pattern (NCC/KNN also high; Macenko+Reinhard mitigate but do not remove; signatures dominate distances and top PCs) is in §4.1–§5 of the same full text — [full text](https://arxiv.org/html/2411.05489v1).
- The "88–98%" figure in the proposal does NOT come from this paper; it matches the PathoROB numbers instead and should be re-attributed there.

### Inferences
- The proposal sentence should read: "linear probe still recovers the source site for >97% of CAMELYON16 patches after Reinhard/Macenko normalisation for most FMs (Kömen et al., AIM-FM @ NeurIPS 2024)".

### Gaps
- None on this item.

## Item 4 — Henriksen inconsistency (Inc) and agreement (Agr) definitions

### Takeaway
Exact formulas recovered from the Methods of arXiv:2602.22347v2 (Henriksen et al., "Enabling clinical use of foundation models for computational pathology", 27,042 WSIs / 6,155 patients / 8 FMs). Both metrics plus the λ-selection rule (c-index − 0.627·Inc on QUASAR-2) are confirmed verbatim.

### Cited Findings
- Paper confirmed: 8 FMs (H-Optimus-0/1, Hibou-L, Phikon-v2, Prov-GigaPath, UNI, UNI2, Virchow2), robustness losses = InfoNCE tile-embedding loss + MSE score loss on co-registered scanner pairs — [full text](https://arxiv.org/html/2602.22347v2).
- Inconsistency: `inconsistency = ( (1/|P|) Σ_p σ_p ) / σ_T`, where σ_p is the score standard deviation for patient p over all scanners S and σ_T is the score standard deviation over all patients and scanners in QUASAR 2 — [full text](https://arxiv.org/html/2602.22347v2).
- Checkpoint selection: `c − k·inconsistency` with c = Harrell's c-index (patient score = mean over scanners) and k = 0.627, "found in internal experiments to balance the 5 to 95 percentile ranges", checkpoints chosen on QUASAR 2 — [full text](https://arxiv.org/html/2602.22347v2).
- Classification agreement: `(1/|Q|) Σ_q |{p : c(p,s_i) = c(p,s_j)}| / |P|` over all WSI-variant pairs q = (s_i, s_j) — [full text](https://arxiv.org/html/2602.22347v2).
- Their Robustness Index is the neighbour-based PathoROB-style RI (R = |SO|/(|SO|+|OS|), k = 50 nearest neighbours, cosine) — [full text](https://arxiv.org/html/2602.22347v2). Note this is a DIFFERENT formula from de Jong's RI even though the proposal uses one name; disambiguate in the proposal.

### Inferences
- The proposal's "λ* = argmax Perf − k·Inc, Henriksen used c-index − 0.627·Inc" is now exactly sourced; the formula block can be copied with the QUASAR-2 caveat (their k came from internal percentile-balancing, not theory).

### Gaps
- Venue is preprint-only (arXiv v2, 12 May 2026); no journal/conference venue verified.

## Item 5 — ScanGen CoV definition

### Takeaway
CoV formula recovered verbatim from §2.1 of arXiv:2507.22092 (Carloni et al., ScanGen). Verdict: **confirmed**.

### Cited Findings
- Paper confirmed: "Pathology Foundation Models are Scanner Sensitive: Benchmark and Mitigation with Contrastive ScanGen Loss", EGFR-from-lung-WSI MIL, 323 specimens × 6 scanners (+1 at 20×) — [full text](https://arxiv.org/html/2507.22092v1).
- `CoV = (1/M) Σ_m ( σ(ŷ_m^{s1},…,ŷ_m^{sS}) / |μ(ŷ_m^{s1},…,ŷ_m^{sS})| )`, σ/μ over the logit predictions of the same specimen across scanners; "Lower CoV means better agreement … the model is less scanner-sensitive" — [full text](https://arxiv.org/html/2507.22092v1).
- ScanGen loss = (1−α)·attract (cosine distance same-specimen/different-scanner) + α·repel (same-scanner/different-specimen, radius r); learns a projection h(·) before the MIL aggregator; needs real paired multi-scanner data — [full text](https://arxiv.org/html/2507.22092v1).

### Inferences
- CoV is a prediction-level metric (logits), while Henriksen's Inc is a score-level metric normalised by population std — the proposal uses both, so state the difference explicitly.

### Gaps
- Venue (reported elsewhere as MedAGI 2025 @ MICCAI oral) not verified on the arXiv page; cite as preprint until confirmed.

## Item 6 — "Near-linear translation on PLISM" in Filiot arXiv:2607.22861

### Takeaway
The sentence exists, in §5 ("Acquisition factors seem linearly encoded in feature space"), with the PLISM/H-Optimus-0 PCA evidence — but it is immediately qualified: invariance is actually learned deep in the transformer blocks, so feature-level correction is only partial. Verdict: **confirmed with the qualification**, which supports the proposal's "feature-level fixes are partial" framing.

### Cited Findings
- Paper confirmed: "Robustifying pathology foundation models via fine-tuning", Filiot et al., arXiv:2607.22861 (24 Jul 2026); +23% mean PathoROB RI (0.72→0.87), +43% cross-benchmark performance; Phaet/Mascaret releases — [arXiv](https://arxiv.org/abs/2607.22861).
- "Figure 3 suggests that the scanner shift is a near-linear offset in the output feature space that could be corrected through feature-level correction" — [full text](https://arxiv.org/html/2607.22861v1).
- "this figure suggests that the scanner shift is a simple, near-linear offset in feature space: the per-scanner point clouds keep a similar shape (color spatial distribution is similar across scanners) and appear largely translated, which would imply that a feature-level correction could undo it" (PCA of H-Optimus-0 on PLISM, fixed GIVH stain) — [full text](https://arxiv.org/html/2607.22861v1).
- "A closer analysis (Figure 4) across network depth actually reveals that invariance is learned deep in the transformer blocks" — [full text](https://arxiv.org/html/2607.22861v1).

### Inferences
- Cite Fig. 3 for the near-linear observation and §5/Fig. 4 for why the proposal does not rely on a global affine map (this also motivates beating FEATMAP in E1).

### Gaps
- Venue is preprint-only; no conference/journal verified.

## Item 7 — PanNormal, ASMIL, LSA/Stain Transformer

### Takeaway
PanNormal paper found (title differs from the shorthand: "Decomposing scanner batch effects and their impact on pathology foundation models", Lee et al., bioRxiv Oct 2026). ASMIL confirmed (arXiv:2603.06658; ICLR 2026 per proceedings link, preprint on arXiv). LSA confirmed as preprint-only (arXiv:2503.06563, no venue). The PanNormal "ridge maps did not transfer to PLISM" finding is confirmed from its full text as captured in note 02.

### Cited Findings
- PanNormal: "Decomposing scanner batch effects and their impact on pathology foundation models", Jonghyun Lee et al. (UPenn/CHOP), bioRxiv 2026.10.07.757122, posted 14 Oct 2026; 103 slides / 37 normal tissue types / 6 scanners / 95,780 matched locations, PLISM external validation; key result "Aligning images and aligning representations are therefore different goals" (Pix2Pix cut image residual 69% but increased UNI distance to target by 27%) — [bioRxiv](https://www.biorxiv.org/content/10.64898/2026.10.07.757122v1).
- Affine non-transfer: paired affine maps with ridge regression (as in FEATMAP) and ComBat gave the largest within-PanNormal gains but ridge maps did not transfer to PLISM — verified from the PanNormal full text in the earlier pass (note 02) — [bioRxiv](https://www.biorxiv.org/content/10.64898/2026.10.07.757122v1).
- ASMIL: "ASMIL: Attention-Stabilized Multiple Instance Learning for Whole Slide Imaging", Ye et al., arXiv:2603.06658 (1 Mar 2026); anchor model + normalised sigmoid + token dropping; up to +6.49% F1; attention consistency = KL divergence between the online model's and the anchor model's attention distributions (temporal self-distillation across epochs), NOT cross-view consistency — [arXiv](https://arxiv.org/abs/2603.06658). ICLR 2026 venue per the [ICLR proceedings page](https://proceedings.iclr.cc/paper_files/paper/2026/hash/dea9b4b6f55ae611c54065d6fc750755-Abstract-Conference.html) captured in note 02; the arXiv page itself shows preprint only.
- LSA: "LSA: Latent Style Augmentation Towards Stain-Agnostic Cervical Cancer Screening", Cai et al., arXiv:2503.06563 (9 Mar 2025): WSAug (WSI-level stain augmentation) trains a Stain Transformer (MoE style mapper) with L1 to the target-style WSI features; single-scanner training, cross-scanner test — [arXiv](https://arxiv.org/abs/2503.06563). No venue on the arXiv page (v1 only).

### Inferences
- Proposal wording: ASMIL must be cited as closest-related on attention KL with the explicit differentiator (anchor-vs-online over time vs. acquisition-view consistency); LSA as closest-related on the mapper with its three differentiators (synthetic WSAug pairs, augmentation-only, no unseen-scanner conditioning); PanNormal non-transfer as the justification for scanner-disjoint evaluation.

### Gaps
- PanNormal is a bioRxiv preprint (Oct 2026); LSA venue unverified — cite both as preprints. ASMIL's ICLR 2026 status rests on the proceedings link from note 02, not on an independent fetch in this pass.

## Item 8 — Classic / methods / dataset citations

### Takeaway
All eight arXiv ids verified exact; both Nature pages opened and confirmed; Macenko/Vahadane/Tellez DOIs confirmed via OpenAlex; PLISM DOI confirmed via its Nature page; CDANN confirmed as Li et al. ECCV 2018 (LNCS chapter DOI). Three venues (TransMIL–NeurIPS 2021, Zhao–ICML 2019, Feydy–AISTATS 2019, Gulrajani–ICLR 2021) rest on arXiv id + community record, not on an independent venue fetch in this pass.

### Cited Findings
- MambaMIL (Yang, Wang, Chen): arXiv:2403.06800 (11 Mar 2024), "MambaMIL: Enhancing Long Sequence Modeling with Sequence Reordering in Computational Pathology" — [arXiv](https://arxiv.org/api/query?search_query=ti:%22MambaMIL%22&max_results=5) (API record); "Our paper got early acceptance by MICCAI 2024!!!" on the official repo — [GitHub](https://github.com/isyangshu/MambaMIL). Verdict: **confirmed** (id + MICCAI 2024).
- TransMIL (Shao et al.): arXiv:2106.00908, "TransMIL: Transformer based Correlated Multiple Instance Learning for Whole Slide Image Classification" — [arXiv record](http://export.arxiv.org/api/query?id_list=2106.00908,1802.04712,1705.08086,1306.0895,1810.08278,2007.01434,1901.09453,2409.09173&max_results=10). NeurIPS 2021 venue not independently re-verified here.
- ABMIL (Ilse et al.): arXiv:1802.04712, "Attention-based Deep Multiple Instance Learning", arXiv comment "ICML 2018 paper" — [arXiv record](http://export.arxiv.org/api/query?id_list=2106.00908,1802.04712,1705.08086,1306.0895,1810.08278,2007.01434,1901.09453,2409.09173&max_results=10). Verdict: **confirmed** (id + ICML 2018).
- CLAM (Lu et al.): "Data-efficient and weakly supervised computational pathology on whole-slide images", *Nat Biomed Eng* 5, 555–570 (2021), https://doi.org/10.1038/s41551-020-00682-w, published 1 Mar 2021 — [Nature](https://www.nature.com/articles/s41551-020-00682-w). Verdict: **confirmed**.
- Macenko ISBI 2009: DOI 10.1109/ISBI.2009.5193250, "A method for normalizing histology slides for quantitative analysis", IEEE ISBI 2009 — [OpenAlex](https://api.openalex.org/works?filter=doi:10.1109/ISBI.2009.5193250%7C10.1109/TMI.2016.2529665%7C10.1016/j.media.2019.101544%7C10.41597/s41597-024-03122-5&select=id,doi,title,publication_year,primary_location,type&per-page=10). Verdict: **confirmed**.
- Vahadane 2016: DOI 10.1109/TMI.2016.2529665, "Structure-Preserving Color Normalization and Sparse Stain Separation for Histological Images", *IEEE TMI* — [OpenAlex](https://api.openalex.org/works?filter=doi:10.1109/ISBI.2009.5193250%7C10.1109/TMI.2016.2529665%7C10.1016/j.media.2019.101544%7C10.41597/s41597-024-03122-5&select=id,doi,title,publication_year,primary_location,type&per-page=10). Verdict: **confirmed** (cite year 2016).
- Tellez 2019: DOI 10.1016/j.media.2019.101544, "Quantifying the effects of data augmentation and stain color normalization in convolutional neural networks for computational pathology", *MedIA* 58 — [OpenAlex](https://api.openalex.org/works?filter=doi:10.1109/ISBI.2009.5193250%7C10.1109/TMI.2016.2529665%7C10.1016/j.media.2019.101544%7C10.41597/s41597-024-03122-5&select=id,doi,title,publication_year,primary_location,type&per-page=10). Verdict: **confirmed**.
- WCT (Li et al.): arXiv:1705.08086, "Universal Style Transfer via Feature Transforms", arXiv comment "Accepted by NIPS 2017" — [arXiv record](http://export.arxiv.org/api/query?id_list=2106.00908,1802.04712,1705.08086,1306.0895,1810.08278,2007.01434,1901.09453,2409.09173&max_results=10). Verdict: **confirmed** (id + NIPS 2017).
- Cuturi 2013: arXiv:1306.0895, "Sinkhorn Distances: Lightspeed Computation of Optimal Transportation Distances", journal-ref "Advances in Neural Information Processing Systems 26, pages 2292–2300, 2013" — [arXiv record](http://export.arxiv.org/api/query?id_list=2106.00908,1802.04712,1705.08086,1306.0895,1810.08278,2007.01434,1901.09453,2409.09173&max_results=10). Verdict: **confirmed** (id + NeurIPS 2013).
- Feydy 2019: arXiv:1810.08278, "Interpolating between Optimal Transport and MMD using Sinkhorn Divergences" — [arXiv record](http://export.arxiv.org/api/query?id_list=2106.00908,1802.04712,1705.08086,1306.0895,1810.08278,2007.01434,1901.09453,2409.09173&max_results=10). AISTATS 2019 venue not independently re-verified here.
- Gulrajani (DomainBed): arXiv:2007.01434, "In Search of Lost Domain Generalization" — [arXiv record](http://export.arxiv.org/api/query?id_list=2106.00908,1802.04712,1705.08086,1306.0895,1810.08278,2007.01434,1901.09453,2409.09173&max_results=10). ICLR 2021 venue not independently re-verified here.
- Zhao 2019: arXiv:1901.09453, "On Learning Invariant Representation for Domain Adaptation" — [arXiv record](http://export.arxiv.org/api/query?id_list=2106.00908,1802.04712,1705.08086,1306.0895,1810.08278,2007.01434,1901.09453,2409.09173&max_results=10). ICML 2019 venue not independently re-verified here.
- CDANN (Li et al.): "Deep Domain Generalization via Conditional Invariant Adversarial Networks", Ya Li et al., 2018, LNCS chapter, DOI 10.1007/978-3-030-01267-0_38 (ECCV 2018 proceedings) — [OpenAlex](https://api.openalex.org/works?search=Deep%20Domain%20Generalization%20via%20Conditional%20Invariant%20Adversarial%20Networks&select=id,doi,title,publication_year,primary_location,authorships&per-page=3). Link: https://doi.org/10.1007/978-3-030-01267-0_38. Verdict: **confirmed** (note: CDANN = class-conditional DANN, also a DomainBed baseline).
- Phikon-v2: arXiv:2409.09173, "Phikon-v2, A large and public feature extractor for biomarker prediction", Filiot et al. — [arXiv record](http://export.arxiv.org/api/query?id_list=2106.00908,1802.04712,1705.08086,1306.0895,1810.08278,2007.01434,1901.09453,2409.09173&max_results=10). Verdict: **confirmed**.
- PLISM: "Registered multi-device/staining histology image dataset for domain-agnostic machine learning models", Ochi et al., *Sci Data* 11:330 (2024), DOI 10.1038/s41597-024-03122-5, published 3 Apr 2024; PLISM-wsi = 3,417 aligned groups × 91 WSIs = 310,947 patches; CC-BY-4.0 figshare — [Nature](https://www.nature.com/articles/s41597-024-03122-5). Verdict: **confirmed**. (OpenAlex did not return this DOI, but the publisher page is authoritative.)

### Inferences
- The four venue attestations not re-verified here (TransMIL, Zhao, Feydy, Gulrajani) are all low-risk standard citations, but the proposal's reference list should keep them marked accordingly until a proceedings check.

### Gaps
- Independent venue fetches for TransMIL (NeurIPS 2021), Zhao (ICML 2019), Feydy (AISTATS 2019), Gulrajani (ICLR 2021) — arXiv ids confirmed, venues not re-verified in this pass.

## Item 9 — 2026 novelty-threat search (paired multi-scanner feature generator + MIL consistency)

### Takeaway
No 2026 workshop/preprint found that trains a feature-space scanner-translation generator on paired multi-scanner data AND uses it to drive MIL consistency training. The direction-A novelty claim stands, but SlideRuler (Oct 2026, NeurIPS 2026 workshop) is a new must-cite adjacent work: it learns a scanner transfer map from paired rescans on SCORPION. Verdict: **no exact competitor found; one close adjacent work identified**.

### Cited Findings
- Closest hit: "One-Slide Calibration of Pathology Foundation Models" (SlideRuler, Hou & Huang), arXiv:2610.08944 (6 Oct 2026), accepted at the NeurIPS 2026 Workshop ASCI: "A transfer map learned from paired rescans enables calibration from a single scan at inference while keeping the foundation model fixed"; 16.3–38.5% embedding-distance reduction across two encoders × five SCORPION scanners — [arXiv record](http://export.arxiv.org/api/query?search_query=all:scanner+AND+all:consistency+AND+all:%22foundation+model%22&max_results=20&sortBy=submittedDate&sortOrder=descending).
- Related 2026 work: "Tempering and few-shot calibration of pathology foundation models…" (Wen et al.), arXiv:2611.31536 (23 Nov 2026): FM fine-tuning cutting cross-scanner prediction differences ~63–81%; FM-level, no generator, no MIL consistency — [arXiv record](http://export.arxiv.org/api/query?search_query=all:scanner+AND+all:consistency+AND+all:%22foundation+model%22&max_results=20&sortBy=submittedDate&sortOrder=descending).
- The remaining 2026 hits in the same query (PET LoRA, brain MRI, ultrasound, CMR, cardiac) are off-topic — [arXiv record](http://export.arxiv.org/api/query?search_query=all:scanner+AND+all:consistency+AND+all:%22foundation+model%22&max_results=20&sortBy=submittedDate&sortOrder=descending).
- Known non-competitors confirmed in earlier notes: FEATMAP (post-hoc OLS affine, no MIL training), ScanGen (contrastive, learns no transfer operator), HistAug (conditional generator on hand-specified transforms, no paired-scanner data), LSA (synthetic pairs, augmentation-only), ContriMix (unpaired synthesis).

### Inferences
- SlideRuler differs on three axes: (1) test-time calibration from same-slide controls vs. training-time synthetic-view consistency; (2) no MIL or attention-level loss; (3) no unseen-scanner conditioning. The proposal should cite it as the nearest 2026 neighbour and state these distinctions explicitly — reviewers will surface it.
- Search was arXiv-API only (web search backend down); a Scholar/Semantic-Scholar sweep of 2026 workshops (MIDL, MICCAI-DAG, NeurIPS workshops) is still warranted before December.

### Gaps
- Full-text check of SlideRuler (transfer-map architecture: linear vs. nonlinear; SCORPION split overlap with the proposal's E2 set) not done — needed to sharpen the differentiation paragraph.
- Google Scholar / Semantic Scholar coverage missing; 2026 workshop papers outside arXiv CS/CV/eess/QM not covered.
