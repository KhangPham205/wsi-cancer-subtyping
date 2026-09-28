# Source Paper Analysis — ClinicGraphRAG

**Paper:** Melon M.M.H. et al., "ClinicGraphRAG knowledge graph and LLM retrieval-augmented
generation for reliable clinical decision support summaries", *Discover Artificial
Intelligence* (2026) 6:833. doi:10.1007/s44163-026-01492-w. Licence CC BY-NC-ND 4.0.
Local copy: `docs/s44163-026-01492-w.pdf` (26 pages, read in full 2026-09-28).

**Purpose of this file:** a faithful, page-referenced extraction of what the paper
specifies, plus the gaps and inconsistencies we must handle when re-implementing
it on whole-slide images (WSI). Downstream planning treats this as the paper spec.

---

## 1. Problem framing (pp. 1–4)

- Separation of **perception** (vision model is the *only* component that classifies)
  from **language** (LLM only explains, conditioned on classifier output + retrieved
  evidence). The LLM is "strictly a language generation component rather than a
  diagnostic engine".
- Positioning: **screening-oriented decision support and education only**; not
  diagnosis, staging, or treatment; clinician review of full context is required.
- Contributions: (1) AGDPF-Net dual-path classifier; (2) ClinicGraphRAG — allowlisted,
  provenance-preserving, safety-governed grounded generation for summaries and
  follow-up Q&A; (3) end-to-end pipeline producing structured web + PDF reports.

## 2. Data & protocol (pp. 6–9, Table 1)

| Item | Paper value |
|------|-------------|
| Modality | 2-D CT images (screenshot-like), 224×224×3 |
| Classes | Normal, Adenocarcinoma, Large Cell Carcinoma, Squamous Cell Carcinoma |
| Original counts | 631 / 337 / 187 / 260 = 1,535 |
| Augmented to | 900 per class = 3,600 (training folds only; "Total 900" in Table 1 is a typo) |
| Split | Stratified 5-fold CV, seed 42; validation folds never augmented/oversampled |
| Leakage controls | Splitting before any transform; duplicate/near-duplicate screening before folds; training-only statistics |
| Public data | Google Drive link (p. 24) — no patient identifiers, so no patient grouping possible |

**Preprocessing (deterministic, per image):** integrity check → 3-channel replicate →
float32 → clip to per-image 1st–99th percentile → *conditional* median filter k=3
(only if salt-and-pepper artefacts) → 5 % border crop per side → aspect-preserving
centre crop → bilinear resize 224 → per-image min–max to [0,1] → ImageNet mean/std.

**Augmentation (train only, random order, on [0,1] before normalisation):** hflip p=.5;
rotation ±15° p=.7; translate ≤5 % p=.5; zoom 0.90–1.10 p=.5; brightness ±0.10 p=.4;
contrast 0.90–1.10 p=.4; Gaussian noise σ∈[0,0.02] p=.3; Gaussian blur k=3 σ=.5 p=.1;
random erasing p=.1 (area 0.02–0.08, aspect 0.3–3.3, fill 0). Intensity inversely
proportional to class frequency; re-sampled per epoch.

## 3. Vision model — AGDPF-Net (pp. 9–12, Fig. 1, Table 2)

- **Branch A:** ConvNeXtV2, ImageNet-pretrained, used as a *fixed feature extractor*
  (stem conv+LN → depthwise conv/LN/GELU/GRN blocks → downsampling → "hierarchical
  feature refinement") → Global Average Pooling → "MLP" alignment/projection.
- **Branch B:** Swin Transformer (stem conv, stride-4 patch embedding, Stages 1–3 of
  blocks: LN → W-MSA → residual → LN → 2-layer MLP → residual) → "final feature map",
  flattened.
- **Fusion:** concatenate [flattened Swin ‖ pooled ConvNeXtV2] → **Channel Attention
  Block** (fully connected layers → attention weights → channel re-weighting) →
  "Feature Fusion" → FC → softmax (4 classes).
- **Interpretability:** Grad-CAM heatmaps (explicitly "association, not causal
  localisation").

**Training config:** AdamW; lr 5e-4 in text/Table 2 but best run uses 1e-4 (Tables 3–4);
batch 32 (Table 2) vs 16 (best run); ≤100 epochs; ReduceLROnPlateau; class-weighted
cross-entropy w_c = N / (K·n_c) computed on the training fold only; dropout 0.35;
weight decay 5e-4; early stopping patience 5 on validation loss, restoring best
checkpoint; RTX 3080 + 32 GB RAM; ≈3 h end to end.

## 4. Reported results (pp. 15–20, Tables 3–6, Figs 3–7)

- Best: train 98.99 % / "test" 98.67 % (AdamW, lr 1e-4, bs 16, 100 epochs).
- 5-fold CV val accuracy 98.74 ± 0.19 vs Swin 98.32 ± 0.24 (+0.42 pp), ConvNeXt-Tiny
  97.36 ± 0.27 (+1.38), ResNet50+MobileNetV2 94.20 ± 0.32 (+4.54), ResNet50
  94.01 ± 0.34 (+4.73); 95 % CIs of Δ; **Welch's t-test + Holm** adjusted p-values;
  **Cohen's d** effect sizes.
- Per-class ROC-AUC: Normal 1.0000, Adeno 0.9999, Large 0.9993, Squamous 0.9989.
  AUPRC: 1.0000 / 0.9959 / 0.9993 / 0.9953.
- **Ablation (Table 5):** single CNN 96.85 acc / 96.40 F1; single transformer
  97.42 / 96.98; dual-path concat only 97.88 / 97.45; dual-path + channel attention
  98.67 / 98.21.

## 5. ClinicGraphRAG (pp. 13–14, Fig. 2)

Pipeline (Fig. 2 bottom row):

1. **Predicted Disease Class** (the structured entry signal; no clinical status is
   inferred beyond the label).
2. **Clinical Query Formulation** — *deterministic* transformation of the predicted
   class into a retrieval query; optional model confidence may be used as an
   auxiliary qualifier, "strictly as model confidence and not as severity or staging".
3. **Embedding Model** → vector.
4. **Vector-based semantic search (Qdrant)** over an **allowlisted curated clinical
   corpus**.
5. **Retrieved Contextual Snippets + Metadata** — payload schema: *source identifier,
   publication year, document section, guideline context, citation trace or document
   ID*.
6. **Domain-Constrained LLM (Qwen2.5-7B-Instruct)** with a **grounded-only input
   interface**: predicted class, optional confidence, retrieved snippets + metadata,
   and the user's question (for follow-ups). Nothing else.
7. **Generated "Treatment Plan Recommendation"** framed as *what typically happens
   next* (confirmation and staging), not patient-specific instructions.
8. **Display via Web Interface + PDF Report Output.**

**Safety governance (prompt templates + post-generation rule-based filters):**
- Mandatory "screening, not diagnosis" disclaimers; clinician review required.
- Encourage consultation with appropriate specialists (radiologist, pulmonologist,
  oncologist; for WSI: pathologist, oncologist, pulmonologist/thoracic surgeon).
- Prohibit medication dosages, prescriptions, and instructions to start/stop/change
  treatment.
- Standardised "what typically happens next" framing when users ask about treatment.
- Emergency-care guidance for urgent symptoms.

**Provenance:** metadata attached to each vector, propagated unchanged into the LLM
input; prompt-level controls require alignment between generated text and retrieved
snippets; outputs preserve snippet-to-text linkage. Mitigations listed: allowlisted
corpus with schema normalisation; metadata validation/filtering before indexing;
snippet–metadata consistency checks at retrieval; post-generation provenance
alignment validation.

**Knowledge graph:** named in the title and as "knowledge structuring", but **no KG
schema, construction, storage, or graph-query procedure is described**. Any KG we
build is our own specification (see §8).

## 6. User-facing output (pp. 20–22, Figs 8–9)

- **Web (Fig. 8):** header "Detected Disease: <class>" + badge "AI Screening Output";
  fixed class list shown; "Uploaded CT Image" panel; "Grad-CAM Visualization" panel
  (Original + Heatmap); **"AI Insight"** paragraph (screening explanation +
  specialist referral + typical next steps + urgent-symptom advice + "do not
  start/change treatment based on this output"); **"Ask a Follow-up Question"** box;
  disclaimer line; **Download Report**; Go Back.
- **PDF (Fig. 9):** image; "Treatment Plan (What usually happens next)"; "Follow-up
  Questions" as *User Query / AI Reply* pairs (examples: "What should I do right
  now?", "What tests or evaluations might the doctor recommend?"); closing safety
  statement. Titled "Disease Diagnosis Report" — contradicts the non-diagnostic
  framing; **we will title ours "AI Screening Support Report"**.

## 7. Limitations admitted by the authors (pp. 22–23)

Single small curated dataset; augmentation may bias toward synthetic patterns; no
external/multi-institutional validation; **no calibration or uncertainty analysis**;
**ClinicGraphRAG retrieval quality, grounding fidelity, provenance correctness and
KG validity were not quantitatively evaluated**; latency, throughput and
clinician-based assessment of summaries not measured.

## 8. Issues we must resolve when re-implementing (our analysis)

| # | Issue in paper | Our handling |
|---|----------------|--------------|
| P1 | Modality is 2-D CT; our app is WSI histopathology (gigapixel, MIL) | AGDPF adapted: dual-path frozen patch encoders → channel-attention fusion → ABMIL (user decision D1) |
| P2 | Hyper-parameters inconsistent (lr 5e-4 vs 1e-4; bs 32 vs 16) | Treat as a small grid; report which is used; select on validation only |
| P3 | "Test" and "validation" conflated in CV results | Patient-grouped stratified 5-fold CV for model selection **plus** a patient-disjoint held-out test evaluated once |
| P4 | No patient grouping possible for their data; near-perfect AUCs suggest leakage risk | TCGA case-level grouping; tissue-source-site awareness; leakage assertions |
| P5 | Image-level augmentation (Table 1) does not transfer to frozen-feature MIL | Class-weighted loss + seeded instance subsampling; stain/colour augmentation only as an optional, separately cached experiment |
| P6 | Grad-CAM on a 224×224 image | ABMIL attention heatmap over patch coordinates (+ optional top-k patch gallery); same "association, not localisation" caveat |
| P7 | KG unspecified | Curated, evidence-linked entity/relation graph used for query expansion and evidence routing (spec in Phase KB) |
| P8 | RAG never evaluated | Retrieval, grounding, citation/provenance, safety and latency evaluation phase (goes beyond paper) |
| P9 | "Disease Diagnosis Report" title | "AI Screening Support Report", non-diagnostic wording enforced by filters |
| P10 | Qwen2.5-7B on RTX 3080 | Qwen2.5-7B-Instruct Q4 via local Ollama on RTX 3050 4 GB (partial CPU offload) — GPU arbitration with feature-extraction worker required (user decision D2) |
| P11 | English only | Bilingual EN/VI output selectable in UI; evidence and citations remain in source language; filters cover both (user decision D4) |

## 9. Component mapping — paper → this project

| Paper component | This project (WSI) | Status before this milestone |
|-----------------|--------------------|------------------------------|
| CT image input + preprocessing | WSI → tissue mask → patch grid (Phase 2) | ✅ shipped |
| ConvNeXtV2 branch (frozen) | Frozen ConvNeXtV2 patch encoder, cached features | ❌ new |
| Swin branch | Frozen Swin patch encoder, cached features | ❌ new |
| Concat + channel attention fusion + FC softmax | Fusion module (concat + channel attention) feeding ABMIL (MIL pooling over patches) + classifier | ABMIL ✅, fusion ❌ |
| 5-fold stratified CV, class-weighted CE, AdamW, ReduceLROnPlateau, early stop | Patient-grouped stratified k-fold + held-out test in `wsi_ai.training` | single split ✅, k-fold ❌ |
| Welch + Holm, Cohen's d, ROC/PR per class | `wsi_ai.evaluation` + experiment reports | partial (metrics ✅) |
| Grad-CAM | Attention heatmap overlay + top-k patches | data ✅ (`attention.h5`), UI ❌ |
| Predicted Disease Class | Registered trained checkpoint → WSI prediction | ⛔ blocked (no labeled data) |
| Clinical Query Formulation | Deterministic query builder from task label + question type | ❌ new |
| Embedding + Qdrant | Local embedding model + Qdrant (embedded/local mode) | ❌ new |
| Allowlisted corpus + metadata schema | Source registry with licences + normalised chunk payloads | ❌ new |
| Knowledge graph | Curated evidence-linked KG | ❌ new |
| Qwen2.5-7B-Instruct grounded-only | Ollama provider behind a provider interface | ❌ new |
| Prompt templates + rule filters | Versioned templates + EN/VI rule engine + citation validator | ❌ new |
| Web "AI Insight" + follow-up Q&A | Analysis/Insight panel + chat in React app | ❌ new |
| PDF report | "AI Screening Support Report" export | ❌ new |
