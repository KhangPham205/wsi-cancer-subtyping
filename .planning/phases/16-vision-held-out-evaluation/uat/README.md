# Phase 16 held-out UI evidence (plan 16-29, Task 1)

Real registered V0, V1 and V4 cards after the 16-02 card update (model-card/1.2, held-out test evaluated, test accessed 1 time(s)),
shown by the real app on scratch copies of the model and processed directories (the raw slide read only). Each image is cropped to
the right panel (column width 380 px, or a widened 640 px column). Before each capture the rendered text of every element inside the
crop was checked: no barcode-prefix string, no GDC UUID, no slide file name, no internal slide, extraction, inference, job or feature id, no
filesystem path. The AI Analysis crops run from the model selector to the held-out caption; the Screening crops run from the
"Held-out test" row to the end of the held-out block (the Model card rows above it, which name the public cohort projects, are outside
the crop).

These are held-out estimates on 30 patients from 5 institutions with wide intervals; they are descriptive and say nothing about
ranking the models. The Vietnamese text is UNVERIFIED (not yet reviewed by a medical translator).

| File | Model | Tab | Language | Column | DOM check |
|------|-------|-----|----------|--------|-----------|
| `v4_en_380px_ai-analysis_held-out-line.png` | V4 | AI Analysis | EN | 380px | no barcode-prefix string, no other identifier; no horizontal scroll |
| `v4_en_380px_screening_model-card_held-out-block.png` | V4 | Screening (Model card) | EN | 380px | no barcode-prefix string, no other identifier; no horizontal scroll |
| `v0_en_380px_ai-analysis_held-out-line.png` | V0 | AI Analysis | EN | 380px | no barcode-prefix string, no other identifier; no horizontal scroll |
| `v0_en_380px_screening_model-card_held-out-block.png` | V0 | Screening (Model card) | EN | 380px | no barcode-prefix string, no other identifier; no horizontal scroll |
| `v1_en_380px_ai-analysis_held-out-line.png` | V1 | AI Analysis | EN | 380px | no barcode-prefix string, no other identifier; no horizontal scroll |
| `v1_en_380px_screening_model-card_held-out-block.png` | V1 | Screening (Model card) | EN | 380px | no barcode-prefix string, no other identifier; no horizontal scroll |
| `v4_en_wide640px_ai-analysis_held-out-line.png` | V4 | AI Analysis | EN | wide640px | no barcode-prefix string, no other identifier; no horizontal scroll |
| `v4_en_wide640px_screening_model-card_held-out-block.png` | V4 | Screening (Model card) | EN | wide640px | no barcode-prefix string, no other identifier; no horizontal scroll |
| `v0_en_wide640px_ai-analysis_held-out-line.png` | V0 | AI Analysis | EN | wide640px | no barcode-prefix string, no other identifier; no horizontal scroll |
| `v0_en_wide640px_screening_model-card_held-out-block.png` | V0 | Screening (Model card) | EN | wide640px | no barcode-prefix string, no other identifier; no horizontal scroll |
| `v1_en_wide640px_ai-analysis_held-out-line.png` | V1 | AI Analysis | EN | wide640px | no barcode-prefix string, no other identifier; no horizontal scroll |
| `v1_en_wide640px_screening_model-card_held-out-block.png` | V1 | Screening (Model card) | EN | wide640px | no barcode-prefix string, no other identifier; no horizontal scroll |
| `v4_vi_380px_ai-analysis_held-out-line.png` | V4 | AI Analysis | VI | 380px | no barcode-prefix string, no other identifier; no horizontal scroll |
| `v4_vi_380px_screening_model-card_held-out-block.png` | V4 | Screening (Model card) | VI | 380px | no barcode-prefix string, no other identifier; no horizontal scroll |
| `v0_vi_380px_ai-analysis_held-out-line.png` | V0 | AI Analysis | VI | 380px | no barcode-prefix string, no other identifier; no horizontal scroll |
| `v0_vi_380px_screening_model-card_held-out-block.png` | V0 | Screening (Model card) | VI | 380px | no barcode-prefix string, no other identifier; no horizontal scroll |
| `v1_vi_380px_ai-analysis_held-out-line.png` | V1 | AI Analysis | VI | 380px | no barcode-prefix string, no other identifier; no horizontal scroll |
| `v1_vi_380px_screening_model-card_held-out-block.png` | V1 | Screening (Model card) | VI | 380px | no barcode-prefix string, no other identifier; no horizontal scroll |
| `v4_vi_wide640px_ai-analysis_held-out-line.png` | V4 | AI Analysis | VI | wide640px | no barcode-prefix string, no other identifier; no horizontal scroll |
| `v4_vi_wide640px_screening_model-card_held-out-block.png` | V4 | Screening (Model card) | VI | wide640px | no barcode-prefix string, no other identifier; no horizontal scroll |
| `v0_vi_wide640px_ai-analysis_held-out-line.png` | V0 | AI Analysis | VI | wide640px | no barcode-prefix string, no other identifier; no horizontal scroll |
| `v0_vi_wide640px_screening_model-card_held-out-block.png` | V0 | Screening (Model card) | VI | wide640px | no barcode-prefix string, no other identifier; no horizontal scroll |
| `v1_vi_wide640px_ai-analysis_held-out-line.png` | V1 | AI Analysis | VI | wide640px | no barcode-prefix string, no other identifier; no horizontal scroll |
| `v1_vi_wide640px_screening_model-card_held-out-block.png` | V1 | Screening (Model card) | VI | wide640px | no barcode-prefix string, no other identifier; no horizontal scroll |


## Re-capture after the attention-line gap fix (plan 16-34, 2026-10-22)

Eight of the screenshots above were re-captured at 16-34 and replace the 16-29 files of the same names: the Screening Model card
held-out block of V4 and V0, EN and VI, at 380 px and at the widened 640 px column
(`v4_en_380px_screening_model-card_held-out-block.png`, `v4_en_wide640px_screening_model-card_held-out-block.png`,
`v0_en_380px_screening_model-card_held-out-block.png`, `v0_en_wide640px_screening_model-card_held-out-block.png`,
`v4_vi_380px_screening_model-card_held-out-block.png`, `v4_vi_wide640px_screening_model-card_held-out-block.png`,
`v0_vi_380px_screening_model-card_held-out-block.png`, `v0_vi_wide640px_screening_model-card_held-out-block.png`).
The AI Analysis crops and all V1 crops show no attention lines and are unchanged from 16-29.

What changed in these eight: the real V4 and V0 cards were re-applied at 16-33 and the UI was corrected at 16-32. The attention block
now shows (1) the randomisation line naming the pre-registered level (instance encoder and attention head re-initialised),
(2) a second randomisation line with the attention-head rho (V4 about -0.497, V0 about -0.270), (3) the 95 % CI of the per-slide
mean on the randomisation and fold-stability brackets (EN and VI), (4) the deletion line with its plain 95 % CI, and (5) the caveat.

Same capture method as 16-29: the real app on scratch copies of the model and processed directories (raw slide read only), the
right-panel crop from the "Held-out test" row to the end of the held-out block. Before each capture the rendered text of the crop
was checked: no barcode-prefix string, no GDC UUID, no slide file name, no internal slide, extraction, inference, job or feature id,
no filesystem path, no 40+ character hex string; no horizontal scroll in the column and no element clipping its own content.
The Vietnamese text is UNVERIFIED (not yet reviewed by a medical translator).
