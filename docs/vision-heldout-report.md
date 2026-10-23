# Held-out evaluation report

Published copy: aggregates only. It holds no slide, patient or inference identifier, no per-slide row and no file path; the full report stays with the run.

## 1. Header

- Run: 20261021-0558_heldout_74321782
- Commit: 76dbaafbd174 (clean working tree)
- Honesty level: TRAINED-ON-REAL
- Access: test accessed 1 time(s); recomputed 0 time(s)
- Lock file sha256 after the access: 51def041de37
- Test set: 30 patients, 30 slides, 5 institutions
- Class counts: LUAD 15, LUSC 15
- Label of every number below: held-out estimate (site-disjoint test; 30 patients, 5 institutions; test accessed 1 time(s))

## 2. Held-out results, V0 to V5

held-out estimate (site-disjoint test; 30 patients, 5 institutions; test accessed 1 time(s)).

Every interval is a patient-cluster stratified bootstrap (B = 10000, seed 1337, percentile), shared by every member; accuracy also carries its Wilson 95 % interval.

| Variant | Registered | ROC-AUC [95 % CI] | Balanced acc. [95 % CI] | Accuracy [95 % CI] | Macro-F1 [95 % CI] |
|---|---|---|---|---|---|
| V0 | yes | 0.716 [0.511, 0.884] | 0.600 [0.433, 0.767] | 0.600 [0.433, 0.767]; Wilson [0.423, 0.754] | 0.600 [0.417, 0.766] |
| V1 | yes | 0.813 [0.631, 0.960] | 0.800 [0.633, 0.933] | 0.800 [0.633, 0.933]; Wilson [0.627, 0.905] | 0.800 [0.633, 0.933] |
| V2 | yes | 0.858 [0.702, 0.973] | 0.700 [0.533, 0.833] | 0.700 [0.533, 0.833]; Wilson [0.521, 0.833] | 0.697 [0.525, 0.833] |
| V3 | yes | 0.813 [0.635, 0.956] | 0.767 [0.600, 0.900] | 0.767 [0.600, 0.900]; Wilson [0.591, 0.882] | 0.766 [0.598, 0.900] |
| V4 (deployed) | yes | 0.827 [0.653, 0.960] | 0.767 [0.600, 0.900] | 0.767 [0.600, 0.900]; Wilson [0.591, 0.882] | 0.766 [0.598, 0.900] |
| V5 | yes | 0.796 [0.609, 0.947] | 0.800 [0.633, 0.933] | 0.800 [0.633, 0.933]; Wilson [0.627, 0.905] | 0.800 [0.633, 0.933] |

Per-class results:

| Variant | Class | Support | Recall [95 % CI] | Precision [95 % CI] | F1 [95 % CI] | PR-AUC [95 % CI] |
|---|---|---|---|---|---|---|
| V0 | LUAD | 15 | 0.600 [0.333, 0.867]; Wilson [0.357, 0.802] | 0.600 [0.417, 0.800] | 0.600 [0.387, 0.774] | 0.769 [0.618, 0.904] |
| V0 | LUSC | 15 | 0.600 [0.333, 0.800]; Wilson [0.357, 0.802] | 0.600 [0.417, 0.800] | 0.600 [0.385, 0.774] | 0.751 [0.597, 0.899] |
| V1 | LUAD | 15 | 0.800 [0.600, 1.000]; Wilson [0.548, 0.930] | 0.800 [0.643, 1.000] | 0.800 [0.640, 0.933] | 0.760 [0.599, 0.966] |
| V1 | LUSC | 15 | 0.800 [0.600, 1.000]; Wilson [0.548, 0.930] | 0.800 [0.643, 1.000] | 0.800 [0.643, 0.933] | 0.854 [0.718, 0.968] |
| V2 | LUAD | 15 | 0.600 [0.333, 0.867]; Wilson [0.357, 0.802] | 0.750 [0.545, 1.000] | 0.667 [0.435, 0.846] | 0.853 [0.716, 0.974] |
| V2 | LUSC | 15 | 0.800 [0.600, 1.000]; Wilson [0.548, 0.930] | 0.667 [0.526, 0.833] | 0.727 [0.581, 0.857] | 0.896 [0.787, 0.979] |
| V3 | LUAD | 15 | 0.733 [0.467, 0.933]; Wilson [0.480, 0.891] | 0.786 [0.615, 1.000] | 0.759 [0.571, 0.903] | 0.781 [0.619, 0.958] |
| V3 | LUSC | 15 | 0.800 [0.600, 1.000]; Wilson [0.548, 0.930] | 0.750 [0.600, 0.929] | 0.774 [0.621, 0.903] | 0.858 [0.730, 0.966] |
| V4 | LUAD | 15 | 0.733 [0.467, 0.933]; Wilson [0.480, 0.891] | 0.786 [0.615, 1.000] | 0.759 [0.571, 0.903] | 0.801 [0.640, 0.963] |
| V4 | LUSC | 15 | 0.800 [0.600, 1.000]; Wilson [0.548, 0.930] | 0.750 [0.600, 0.929] | 0.774 [0.615, 0.903] | 0.863 [0.735, 0.967] |
| V5 | LUAD | 15 | 0.800 [0.600, 1.000]; Wilson [0.548, 0.930] | 0.800 [0.643, 1.000] | 0.800 [0.640, 0.933] | 0.747 [0.588, 0.953] |
| V5 | LUSC | 15 | 0.800 [0.600, 1.000]; Wilson [0.548, 0.930] | 0.800 [0.643, 1.000] | 0.800 [0.643, 0.933] | 0.845 [0.709, 0.965] |

Confusion matrix of the deployed variant (rows=true class, columns=predicted class):

| True \ predicted | LUAD | LUSC |
|---|---|---|
| LUAD | 11 | 4 |
| LUSC | 3 | 12 |

Selective prediction (deployed variant):

No bands are reported (no bands defined): none is derived from these slides.

Auxiliary models (fold and seed refits; auxiliary model; not an estimate of any deployed model):

| Role | Variant | Models | ROC-AUC min / median / max | Accuracy min / median / max |
|---|---|---|---|---|
| fold | V0 | 15 | 0.520 / 0.707 / 0.876 | 0.500 / 0.633 / 0.833 |
| fold | V4 | 15 | 0.729 / 0.769 / 0.858 | 0.633 / 0.700 / 0.800 |
| seed | V4 | 2 | 0.809 / 0.822 / 0.836 | 0.733 / 0.750 / 0.767 |

## 3. CV versus held-out test

CV values: model-selection estimate (site-preserved 5×3 CV on the development set).
Test values: held-out estimate (site-disjoint test; 30 patients, 5 institutions; test accessed 1 time(s)).

| Variant | CV ROC-AUC mean ± SD [corrected 95 % CI] | Held-out ROC-AUC [95 % CI] | CV minus test |
|---|---|---|---|
| V0 | 0.737 ± 0.099 [0.618, 0.856] | 0.716 [0.511, 0.884] | 0.021 |
| V1 | 0.807 ± 0.057 [0.738, 0.876] | 0.813 [0.631, 0.960] | -0.006 |
| V2 | 0.802 ± 0.075 [0.712, 0.893] | 0.858 [0.702, 0.973] | -0.055 |
| V3 | 0.812 ± 0.064 [0.736, 0.889] | 0.813 [0.635, 0.956] | -0.001 |
| V4 (deployed) | 0.824 ± 0.054 [0.759, 0.889] | 0.827 [0.653, 0.960] | -0.003 |
| V5 | 0.816 ± 0.067 [0.735, 0.897] | 0.796 [0.609, 0.947] | 0.021 |

CV minus test is descriptive; CV model-selection estimate minus held-out test value, from different data.

## 4. Descriptive comparisons

Descriptive paired comparisons on the held-out test (paired patient-cluster bootstrap and the exact McNemar test on the discordant pairs; multiplicity: none — descriptive). Descriptive only: the held-out set is too small to rank variants.

| ID | Comparison (a − b) | ΔAUC [95 % CI] | ΔAccuracy [95 % CI] | Exact McNemar |
|---|---|---|---|---|
| T-H1 | V4 − V3 | 0.013 [-0.018, 0.053] | 0.000 [-0.100, 0.100] | b = 1, c = 1; p = 1.000 |
| T-H2 | V3 − V1 | 0.000 [-0.044, 0.040] | -0.033 [-0.100, 0.000] | b = 0, c = 1; p = 1.000 |
| T-H3 | V4 − V0 | 0.111 [-0.022, 0.262] | 0.167 [0.033, 0.300] | b = 5, c = 0; p = 0.062 |
| T-D1 | V1 − V2 | -0.044 [-0.142, 0.036] | 0.100 [0.000, 0.200] | b = 3, c = 0; p = 0.250 |
| T-D2 | V5 − V4 | -0.031 [-0.098, 0.031] | 0.033 [0.000, 0.100] | b = 1, c = 0; p = 1.000 |

- T-H1 (V4 − V3): Descriptive test-set difference V4 − V3: Δ = +0.013, 95 % CI [-0.018, 0.053] (not a confirmatory test; n = 30)
  - Phase 9 CV, confirmatory wording: No detectable difference at this sample size between V4 and V3 (Δ = +0.011, 95 % CI [-0.053, 0.075], Holm-adjusted p = 1.00).
- T-H2 (V3 − V1): Descriptive test-set difference V3 − V1: Δ = +0.000, 95 % CI [-0.044, 0.040] (not a confirmatory test; n = 30)
  - Phase 9 CV, confirmatory wording: No detectable difference at this sample size between V3 and V1 (Δ = +0.006, 95 % CI [-0.046, 0.057], Holm-adjusted p = 1.00).
- T-H3 (V4 − V0): Descriptive test-set difference V4 − V0: Δ = +0.111, 95 % CI [-0.022, 0.262] (not a confirmatory test; n = 30) Confound (R-24): V0 reads 256-native patches, V1-V5 read the 256→224 bicubic resize, so this comparison also contains the input-size change.
  - Phase 9 CV, confirmatory wording: No detectable difference at this sample size between V4 and V0 (Δ = +0.087, 95 % CI [-0.016, 0.189], Holm-adjusted p = 0.273). Confound (R-24): V0 reads 256-native patches, V1-V5 read the 256→224 bicubic resize, so this comparison also contains the input-size change.
- T-D1 (V1 − V2): Descriptive test-set difference V1 − V2: Δ = -0.044, 95 % CI [-0.142, 0.036] (not a confirmatory test; n = 30)
- T-D2 (V5 − V4): Descriptive test-set difference V5 − V4: Δ = -0.031, 95 % CI [-0.098, 0.031] (not a confirmatory test; n = 30)

The exact McNemar test needs at least 6 discordant slides in one direction to reach p < 0.05.

H2 comparator: V1 (V1 or V2 with higher CV mean ROC-AUC; chosen by the higher mean unit ROC-AUC over 15 paired units); it is never re-chosen on the test.

## 5. Calibration

Brier is the headline; ECE at n≈30 is noisy and biased upward. T fitted on pooled CV out-of-fold logits, never on the test.

| Variant | T | Brier before T [95 % CI] | Brier after T [95 % CI] | NLL before / after | ECE (5 equal-mass bins) before / after | ECE (10 equal-width bins) before / after |
|---|---|---|---|---|---|---|
| V0 | 1.205 | 0.227 [0.148, 0.312] | 0.219 [0.148, 0.294] | 0.628 / 0.612 | 0.181 / 0.164 | 0.202 / 0.188 |
| V1 | 1.782 | 0.183 [0.092, 0.292] | 0.180 [0.112, 0.261] | 0.610 / 0.543 | 0.118 / 0.100 | 0.138 / 0.130 |
| V2 | 2.368 | 0.176 [0.107, 0.252] | 0.176 [0.136, 0.218] | 0.505 / 0.529 | 0.106 / 0.146 | 0.144 / 0.129 |
| V3 | 2.646 | 0.175 [0.092, 0.270] | 0.184 [0.137, 0.235] | 0.544 / 0.550 | 0.095 / 0.109 | 0.101 / 0.110 |
| V4 | 1.758 | 0.184 [0.088, 0.295] | 0.173 [0.101, 0.256] | 0.592 / 0.519 | 0.111 / 0.090 | 0.136 / 0.076 |
| V5 | 1.857 | 0.179 [0.100, 0.274] | 0.185 [0.129, 0.250] | 0.571 / 0.557 | 0.132 / 0.128 | 0.159 / 0.146 |

The intervals of NLL and ECE are in the calibration file of the run.

## 6. Strata

### V4 (deployed)

descriptive; too small for inference.

| Stratum | Level | n | Class counts | Accuracy [Wilson 95 %] | Brier | ROC-AUC |
|---|---|---|---|---|---|---|
| site_id | asterand | 6 | LUAD 3, LUSC 3 | 0.833 [0.436, 0.970] | 0.049 | 1.000 |
| site_id | fox_chase_cancer_center | 6 | LUAD 3, LUSC 3 | 1.000 [0.610, 1.000] | 0.046 | 1.000 |
| site_id | johns_hopkins | 6 | LUAD 3, LUSC 3 | 0.833 [0.436, 0.970] | 0.161 | 0.778 |
| site_id | ontario_institute_for_cancer_research | 6 | LUAD 3, LUSC 3 | 0.667 [0.300, 0.903] | 0.293 | 0.889 |
| site_id | thoraxklinik_at_university_hospital_heidelberg | 6 | LUAD 3, LUSC 3 | 0.500 [0.188, 0.812] | 0.374 | 0.556 |
| scanner_id | SS1281 | 6 | LUAD 3, LUSC 3 | 0.667 [0.300, 0.903] | 0.293 | 0.889 |
| scanner_id | SS1302 | 7 | LUAD 4, LUSC 3 | 0.857 [0.487, 0.974] | 0.043 | 1.000 |
| scanner_id | SS1436CNTLR | < 5 | suppressed | suppressed (n < 5) | suppressed (n < 5) | suppressed (n < 5) |
| scanner_id | SS1552CNTLR | < 5 | suppressed | suppressed (n < 5) | suppressed (n < 5) | suppressed (n < 5) |
| scanner_id | SS1763CNTLR | < 5 | suppressed | suppressed (n < 5) | suppressed (n < 5) | suppressed (n < 5) |
| scanner_id | SS1764CNTLR | < 5 | suppressed | suppressed (n < 5) | suppressed (n < 5) | suppressed (n < 5) |
| scanner_id | W1073404 | 6 | LUAD 3, LUSC 3 | 0.500 [0.188, 0.812] | 0.374 | 0.556 |
| mag_class | 20x | 6 | LUAD 3, LUSC 3 | 0.667 [0.300, 0.903] | 0.293 | 0.889 |
| mag_class | 40x | 24 | LUAD 12, LUSC 12 | 0.792 [0.595, 0.908] | 0.157 | 0.847 |
| compression | J2K | 7 | LUAD 4, LUSC 3 | 0.857 [0.487, 0.974] | 0.043 | 1.000 |
| compression | JPEG | 23 | LUAD 11, LUSC 12 | 0.739 [0.535, 0.875] | 0.227 | 0.758 |

### V0 (baseline)

descriptive; too small for inference.

| Stratum | Level | n | Class counts | Accuracy [Wilson 95 %] | Brier | ROC-AUC |
|---|---|---|---|---|---|---|
| site_id | asterand | 6 | LUAD 3, LUSC 3 | 0.667 [0.300, 0.903] | 0.173 | 0.889 |
| site_id | fox_chase_cancer_center | 6 | LUAD 3, LUSC 3 | 0.667 [0.300, 0.903] | 0.167 | 0.889 |
| site_id | johns_hopkins | 6 | LUAD 3, LUSC 3 | 0.667 [0.300, 0.903] | 0.191 | 0.778 |
| site_id | ontario_institute_for_cancer_research | 6 | LUAD 3, LUSC 3 | 0.500 [0.188, 0.812] | 0.311 | 0.444 |
| site_id | thoraxklinik_at_university_hospital_heidelberg | 6 | LUAD 3, LUSC 3 | 0.500 [0.188, 0.812] | 0.296 | 0.667 |
| scanner_id | SS1281 | 6 | LUAD 3, LUSC 3 | 0.500 [0.188, 0.812] | 0.311 | 0.444 |
| scanner_id | SS1302 | 7 | LUAD 4, LUSC 3 | 0.714 [0.359, 0.918] | 0.167 | 0.833 |
| scanner_id | SS1436CNTLR | < 5 | suppressed | suppressed (n < 5) | suppressed (n < 5) | suppressed (n < 5) |
| scanner_id | SS1552CNTLR | < 5 | suppressed | suppressed (n < 5) | suppressed (n < 5) | suppressed (n < 5) |
| scanner_id | SS1763CNTLR | < 5 | suppressed | suppressed (n < 5) | suppressed (n < 5) | suppressed (n < 5) |
| scanner_id | SS1764CNTLR | < 5 | suppressed | suppressed (n < 5) | suppressed (n < 5) | suppressed (n < 5) |
| scanner_id | W1073404 | 6 | LUAD 3, LUSC 3 | 0.500 [0.188, 0.812] | 0.296 | 0.667 |
| mag_class | 20x | 6 | LUAD 3, LUSC 3 | 0.500 [0.188, 0.812] | 0.311 | 0.444 |
| mag_class | 40x | 24 | LUAD 12, LUSC 12 | 0.625 [0.427, 0.788] | 0.206 | 0.771 |
| compression | J2K | 7 | LUAD 4, LUSC 3 | 0.714 [0.359, 0.918] | 0.167 | 0.833 |
| compression | JPEG | 23 | LUAD 11, LUSC 12 | 0.565 [0.368, 0.744] | 0.246 | 0.659 |

Levels with fewer than 5 slides show neither their size nor their class counts: a smaller level would be a per-slide row.

## 7. Attention checks and caveats

- Source: attention checks of access 1.
- Label: held-out estimate (site-disjoint test; 30 patients, 5 institutions; test accessed 1 time(s)).
- Randomisation (D-23 as amended 2026-10-19): the Phase 10 library scheme, with cumulative stages, the seed + stage index per stage and each stage resetting its own module.modules(); the 20 recipes rand:<parent>:<stage>:<seed> describe it. Deletion (D-24 as amended 2026-10-19): the random baseline keeps the Phase 10 library RNG, numpy default_rng((seed, q)) shared across slides, with the mean taken over the random draws.

### Parameter randomisation

V0: 10 frozen recipes (cumulative stages, seeds [1337, 1338, 1339, 1340, 1341]).

| Stage | Median rho | Mean rho [95 % CI of the mean] | Median abs. rho | Mean top-10 % Jaccard | Slides |
|---|---|---|---|---|---|
| attention_head (attention_uv) | -0.270 | -0.277 [-0.320, -0.235] | 0.270 | 0.137 | 30 |
| encoder_and_head (instance_encoder) | -0.006 | 0.021 [-0.011, 0.058] | 0.035 | 0.072 | 30 |

Flag (a flag, not a gate): median |rho| >= 0.5 at instance_encoder; insensitive_to_parameters = False.

V4: 10 frozen recipes (cumulative stages, seeds [1337, 1338, 1339, 1340, 1341]).

| Stage | Median rho | Mean rho [95 % CI of the mean] | Median abs. rho | Mean top-10 % Jaccard | Slides |
|---|---|---|---|---|---|
| attention_head (attention_uv) | -0.497 | -0.505 [-0.546, -0.463] | 0.497 | 0.093 | 30 |
| encoder_and_head (instance_encoder) | 0.013 | 0.015 [-0.020, 0.051] | 0.058 | 0.070 | 30 |

Flag (a flag, not a gate): median |rho| >= 0.5 at instance_encoder; insensitive_to_parameters = False.

### Deletion

Reading: a larger drop for top-attended patches is consistent with reliance on them; it does not validate localisation. Score: predicted_class_probability_raw; random draws: 20.

V0:

| Removed | Mean drop (top-attended) | Mean drop (random) | Mean d [95 % CI] | Flip rate (top) | Flip rate (random) |
|---|---|---|---|---|---|
| 1 % | 0.026 | -0.000 | 0.026 [-0.018, 0.074] | 0.100 | 0.000 |
| 5 % | 0.076 | -0.000 | 0.076 [0.004, 0.149] | 0.233 | 0.000 |
| 10 % | 0.120 | 0.000 | 0.120 [0.032, 0.209] | 0.367 | 0.000 |
| 20 % | 0.162 | -0.000 | 0.162 [0.063, 0.263] | 0.367 | 0.000 |

V4:

| Removed | Mean drop (top-attended) | Mean drop (random) | Mean d [95 % CI] | Flip rate (top) | Flip rate (random) |
|---|---|---|---|---|---|
| 1 % | 0.022 | 0.000 | 0.022 [-0.012, 0.058] | 0.067 | 0.012 |
| 5 % | 0.110 | -0.000 | 0.111 [0.026, 0.201] | 0.233 | 0.007 |
| 10 % | 0.183 | 0.000 | 0.183 [0.072, 0.300] | 0.267 | 0.015 |
| 20 % | 0.261 | -0.000 | 0.262 [0.118, 0.412] | 0.433 | 0.013 |

### Stability

Top-k fraction for the Jaccard overlap: 0.100.

| Pairing | Models | Pairs per slide | rho: median / mean [95 % CI] | Jaccard: median / mean [95 % CI] |
|---|---|---|---|---|
| V0 fold, within repeat | 15 | 30 | 0.429 / 0.450 [0.407, 0.494] | 0.282 / 0.290 [0.258, 0.326] |
| V0 fold, frozen vs fold | 16 | 15 | 0.560 / 0.559 [0.515, 0.603] | 0.368 / 0.362 [0.325, 0.401] |
| V4 fold, within repeat | 15 | 30 | 0.659 / 0.632 [0.579, 0.683] | 0.423 / 0.419 [0.386, 0.453] |
| V4 fold, frozen vs fold | 16 | 15 | 0.704 / 0.690 [0.639, 0.740] | 0.471 / 0.454 [0.415, 0.493] |
| V4 seed | 3 | 3 | 0.952 / 0.947 [0.936, 0.957] | 0.725 / 0.706 [0.664, 0.744] |

### Channel gate (V4)

channel-gate summary, not importance; association only.

| Branch | Mean gate | Attention-weighted mean gate |
|---|---|---|
| cnn | 0.541 | 0.551 |
| transformer | 0.533 | 0.541 |

### Caveats

- attention is not explanation (Jain & Wallace 2019)
- association, not localisation
- TCGA DX slides have no region annotations, so no localisation accuracy is claimed
- the top-k gallery is not pathologist-reviewed

## 8. Paper comparison (Tables 3 to 5, per-class AUC and AUPRC)

Every paper value below is a result for the modality "2-D CT, 4 classes" under this protocol: 5-fold CV; 'test' and validation conflated (PAPER.md P3). None is comparable with these whole-slide, 2-class results; each row names its page and is marked not comparable.

Config note (Tables 3 and 4): the best Table-3 rows use different optimiser/lr/batch settings, although p. 15 claims one configuration and Table 4 a unified lr 1e-4 / batch 16.

Our CV values carry the label: model-selection estimate (site-preserved 5×3 CV on the development set). Our test values carry the label: held-out estimate (site-disjoint test; 30 patients, 5 institutions; test accessed 1 time(s)).
Our accuracies and AUCs are fractions between 0 and 1; the paper's are percentages (Tables 3 to 5) or fractions (AUC, AUPRC).

### Table 3: paper train and "test" accuracy per optimiser, learning rate and batch size

The paper's "test" column is its CV validation figure: model-selection, not test (PAPER.md P3).

| Model | Optimiser | Learning rate | Batch size | Train acc. (%) | "Test" acc. (%) | Source |
|---|---|---|---|---|---|---|
| AGDPF-Net | AdamW | 1e-05 | 16 | 98.78 | 98.46 | p. 16, not comparable |
| AGDPF-Net | AdamW | 1e-05 | 32 | 98.61 | 98.28 | p. 16, not comparable |
| AGDPF-Net | SGD | 1e-05 | 16 | 98.37 | 98.02 | p. 16, not comparable |
| AGDPF-Net | AdamW | 0.0001 | 16 | 98.99 | 98.67 | p. 16, not comparable |
| AGDPF-Net | AdamW | 0.0001 | 32 | 98.84 | 98.51 | p. 16, not comparable |
| AGDPF-Net | SGD | 0.0001 | 32 | 98.58 | 98.23 | p. 16, not comparable |
| AGDPF-Net | AdamW | 0.001 | 16 | 98.41 | 98.08 | p. 16, not comparable |
| AGDPF-Net | AdamW | 0.001 | 32 | 98.19 | 97.85 | p. 16, not comparable |
| AGDPF-Net | SGD | 0.001 | 16 | 97.94 | 97.59 | p. 16, not comparable |
| Swin Transformer | AdamW | 1e-05 | 16 | 98.49 | 98.16 | p. 16, not comparable |
| Swin Transformer | AdamW | 1e-05 | 32 | 98.31 | 97.97 | p. 16, not comparable |
| Swin Transformer | SGD | 1e-05 | 32 | 98.06 | 97.71 | p. 16, not comparable |
| Swin Transformer | AdamW | 0.0001 | 16 | 98.57 | 98.38 | p. 16, not comparable |
| Swin Transformer | AdamW | 0.0001 | 32 | 98.55 | 98.21 | p. 16, not comparable |
| Swin Transformer | SGD | 0.0001 | 16 | 98.29 | 97.94 | p. 16, not comparable |
| Swin Transformer | AdamW | 0.001 | 16 | 98.12 | 97.78 | p. 16, not comparable |
| Swin Transformer | AdamW | 0.001 | 32 | 97.89 | 97.54 | p. 16, not comparable |
| Swin Transformer | SGD | 0.001 | 32 | 97.63 | 97.27 | p. 16, not comparable |
| ConvNeXt-Tiny | AdamW | 1e-05 | 16 | 97.11 | 96.88 | p. 16, not comparable |
| ConvNeXt-Tiny | AdamW | 1e-05 | 32 | 97.93 | 97.58 | p. 16, not comparable |
| ConvNeXt-Tiny | SGD | 1e-05 | 16 | 97.67 | 97.31 | p. 16, not comparable |
| ConvNeXt-Tiny | AdamW | 0.0001 | 16 | 97.59 | 97.25 | p. 16, not comparable |
| ConvNeXt-Tiny | AdamW | 0.0001 | 32 | 98.17 | 97.82 | p. 16, not comparable |
| ConvNeXt-Tiny | SGD | 0.0001 | 32 | 97.90 | 97.54 | p. 16, not comparable |
| ConvNeXt-Tiny | AdamW | 0.001 | 16 | 97.72 | 97.37 | p. 16, not comparable |
| ConvNeXt-Tiny | AdamW | 0.001 | 32 | 97.48 | 97.12 | p. 16, not comparable |
| ConvNeXt-Tiny | SGD | 0.001 | 16 | 97.21 | 96.84 | p. 16, not comparable |
| ResNet50 + MobileNetV2 | AdamW | 1e-05 | 16 | 95.76 | 95.41 | p. 16, not comparable |
| ResNet50 + MobileNetV2 | AdamW | 1e-05 | 32 | 95.56 | 95.20 | p. 16, not comparable |
| ResNet50 + MobileNetV2 | SGD | 1e-05 | 32 | 94.29 | 93.92 | p. 16, not comparable |
| ResNet50 + MobileNetV2 | AdamW | 0.0001 | 16 | 95.68 | 94.21 | p. 16, not comparable |
| ResNet50 + MobileNetV2 | AdamW | 0.0001 | 32 | 95.80 | 95.43 | p. 16, not comparable |
| ResNet50 + MobileNetV2 | SGD | 0.0001 | 16 | 94.52 | 94.14 | p. 16, not comparable |
| ResNet50 + MobileNetV2 | AdamW | 0.001 | 16 | 94.35 | 94.09 | p. 16, not comparable |
| ResNet50 + MobileNetV2 | AdamW | 0.001 | 32 | 94.10 | 94.73 | p. 16, not comparable |
| ResNet50 + MobileNetV2 | SGD | 0.001 | 32 | 93.82 | 93.44 | p. 16, not comparable |
| ResNet50 | AdamW | 1e-05 | 16 | 95.38 | 95.02 | p. 16, not comparable |
| ResNet50 | AdamW | 1e-05 | 32 | 95.17 | 94.80 | p. 16, not comparable |
| ResNet50 | SGD | 1e-05 | 16 | 91.89 | 91.51 | p. 16, not comparable |
| ResNet50 | AdamW | 0.0001 | 16 | 94.93 | 94.08 | p. 16, not comparable |
| ResNet50 | AdamW | 0.0001 | 32 | 93.41 | 93.03 | p. 16, not comparable |
| ResNet50 | SGD | 0.0001 | 32 | 93.12 | 93.73 | p. 16, not comparable |
| ResNet50 | AdamW | 0.001 | 16 | 92.96 | 92.59 | p. 16, not comparable |
| ResNet50 | AdamW | 0.001 | 32 | 94.70 | 94.32 | p. 16, not comparable |
| ResNet50 | SGD | 0.001 | 16 | 94.41 | 94.02 | p. 16, not comparable |

Our counterpart is the Phase 7 pilot G (model-selection, not test): learning-rate grid {0.0001, 0.0005} on V0, repeat 0, metric mean_fold_roc_auc; chosen learning rate 0.0001 (pilot_g), shared by every variant; one bag per optimiser step replaces a batch size.

### Table 4: paper CV accuracy against our CV and held-out test values

| Paper row | Our variant | Paper CV acc. (%) ± SD | Our CV (Phase 9; model-selection) | Our test [95 % CI] | Source |
|---|---|---|---|---|---|
| Swin Transformer | V2 | 98.32 ± 0.24 | ROC-AUC 0.802 ± 0.075; accuracy 0.731 | ROC-AUC 0.858 [0.702, 0.973]; accuracy 0.700 [0.533, 0.833] | p. 17, not comparable |
| ConvNeXt-Tiny | V1 (ours ConvNeXtV2-T) | 97.36 ± 0.27 | ROC-AUC 0.807 ± 0.057; accuracy 0.722 | ROC-AUC 0.813 [0.631, 0.960]; accuracy 0.800 [0.633, 0.933] | p. 17, not comparable |
| ResNet50 + MobileNetV2 | not reproduced | 94.20 ± 0.32 | not reproduced | not reproduced | p. 17, not comparable |
| ResNet50 | V0 | 94.01 ± 0.34 | ROC-AUC 0.737 ± 0.099; accuracy 0.661 | ROC-AUC 0.716 [0.511, 0.884]; accuracy 0.600 [0.433, 0.767] | p. 17, not comparable |
| AGDPF-Net (proposed) | V4 | 98.74 ± 0.19 | ROC-AUC 0.824 ± 0.054; accuracy 0.728 | ROC-AUC 0.827 [0.653, 0.960]; accuracy 0.767 [0.600, 0.900] | p. 17, not comparable |

Paper statistics next to ours (the paper compares AGDPF-Net with each row):

| Paper comparison | Paper Δ (pp) [95 % CI] | Paper Welch p | Paper Holm p | Paper d | Our CV statistic (Phase 9, corrected t and Holm) | Our test ΔAUC (descriptive) | Source |
|---|---|---|---|---|---|---|---|
| AGDPF-Net vs Swin Transformer | 0.42 [0.10, 0.74] | 0.01638 | 0.01638 | 1.94 | not computed: V4 versus V2 is not in the pre-registered family H1 to H3 | not computed: V4 − V2 is not a pair of the plan | p. 17, not comparable |
| AGDPF-Net vs ConvNeXt-Tiny | 1.38 [1.03, 1.73] | 2.836e-05 | 5.671e-05 | 5.91 | not computed: V4 versus V1 is not in the pre-registered family H1 to H3 | not computed: V4 − V1 is not a pair of the plan | p. 17, not comparable |
| AGDPF-Net vs ResNet50 + MobileNetV2 | 4.54 [4.14, 4.94] | 5.888e-08 | 2.355e-07 | 17.25 | not reproduced | not reproduced | p. 17, not comparable |
| AGDPF-Net vs ResNet50 | 4.73 [4.31, 5.15] | 9.544e-08 | 2.863e-07 | 17.17 | H3 V4 vs V0: mean Δ +0.087 [-0.016, 0.189], corrected t = 1.816 (df 14), Holm p = 0.273, d_z = 1.022 | T-H3 V4 − V0: ΔAUC 0.111 [-0.022, 0.262] (descriptive) | p. 17, not comparable |

### Table 5: paper ablation next to ours

| Paper row | Our variant | Paper acc. / F1 (%) | Our CV acc. / macro-F1 / ROC-AUC (Phase 9; model-selection) | Our test acc. / macro-F1 / ROC-AUC [95 % CI] | Source |
|---|---|---|---|---|---|
| Single CNN (ConvNeXtV2) | V1 | 96.85 / 96.40 | 0.722 / 0.717 / 0.807 | 0.800 [0.633, 0.933] / 0.800 [0.633, 0.933] / 0.813 [0.631, 0.960] | p. 19, not comparable |
| Single transformer (Swin) | V2 | 97.42 / 96.98 | 0.731 / 0.717 / 0.802 | 0.700 [0.533, 0.833] / 0.697 [0.525, 0.833] / 0.858 [0.702, 0.973] | p. 19, not comparable |
| Dual-path (no fusion learning) (ConvNeXtV2 + Swin, concatenation only) | V3 | 97.88 / 97.45 | 0.708 / 0.700 / 0.812 | 0.767 [0.600, 0.900] / 0.766 [0.598, 0.900] / 0.813 [0.635, 0.956] | p. 19, not comparable |
| Dual-path + Attention (Proposed) (ConvNeXtV2 + Swin, fusion, channel attention) | V4 | 98.67 / 98.21 | 0.728 / 0.720 / 0.824 | 0.767 [0.600, 0.900] / 0.766 [0.598, 0.900] / 0.827 [0.653, 0.960] | p. 19, not comparable |
| V5 control (parameter-matched residual MLP; no paper row) | V5 | no paper row | 0.742 / 0.733 / 0.816 | 0.800 [0.633, 0.933] / 0.800 [0.633, 0.933] / 0.796 [0.609, 0.947] | ours only; no paper row |

### Per-class AUC and AUPRC

The paper's classes are one-versus-rest on 4 CT classes; ours is the deployed variant V4 on LUAD versus LUSC (binary ROC-AUC with LUSC positive, PR-AUC per class).

| Paper class | Paper AUC | Paper AUPRC | Our class | Our binary ROC-AUC (V4) [95 % CI] | Our PR-AUC [95 % CI] | Source |
|---|---|---|---|---|---|---|
| Normal | 1.0000 | 1.0000 | no counterpart (2-class task) | no counterpart | no counterpart | p. 17 and p. 18, not comparable |
| Adenocarcinoma | 0.9999 | 0.9959 | LUAD | 0.827 [0.653, 0.960] | 0.801 [0.640, 0.963] | p. 17 and p. 18, not comparable |
| Large cell carcinoma | 0.9993 | 0.9993 | no counterpart (2-class task) | no counterpart | no counterpart | p. 17 and p. 18, not comparable |
| Squamous cell carcinoma | 0.9989 | 0.9953 | LUSC | 0.827 [0.653, 0.960] | 0.863 [0.735, 0.967] | p. 17 and p. 18, not comparable |

## 9. Small-n statement

The test cannot rank variants.

- This run has 30 test patients (LUAD 15, LUSC 15). The deployed variant's accuracy has a Wilson 95 % interval of [0.591, 0.882] and its ROC-AUC a bootstrap 95 % interval of [0.653, 0.960]: these widths are what the data allow.
- Planning values for 30 test patients, 15 per class (EVALUATION §3.8, DATASET §7.2; a-priori, not measured from these data): the Wilson accuracy interval is about ±11 to ±13 percentage points (27 of 30 correct gives [0.744, 0.965]); the ROC-AUC half-width is about ±0.117 at an AUC of 0.90 (Hanley-McNeil); the smallest detectable paired ΔAUC is about 0.149.
- The exact McNemar test needs at least 6 discordant slides in one direction to reach p < 0.05.
- Every comparison here is descriptive: differences between variants are not ranked, and claims about variants stay with the Phase 9 corrected CV tests (section 4).

## 10. Deviations and reruns

Deviations from the paper (PAPER.md §8) and the design choices of R-24:

- P1: The task is whole-slide multiple-instance learning (two frozen ImageNet encoders fused per patch inside the ABMIL instance encoder), not the paper's 2-D CT image classifier.
- P2: The learning rate comes from the pre-registered pilot G (grid 1e-4 and 5e-4 on V0, repeat 0) and is shared by every variant; the optimiser, learning-rate and batch-size grid of Table 3 is not reproduced.
- P3: A real held-out test (site-disjoint, one lock keyed by the test membership, every access and rerun counted and disclosed) replaces the paper's conflation of "test" and validation; CV scores here are model-selection estimates.
- P4: Folds and the test are grouped by institution and patient with leakage checks, unlike the paper's image-level 5-fold CV; there is one DX slide per patient, so slides are patients.
- P5: No image augmentation: class-weighted loss and seeded instance subsampling on frozen features.
- P6: Attention checks (parameter randomisation, deletion against random removal, fold and seed stability) replace Grad-CAM; attention is an association, not a localisation.
- R-24: Test comparisons are descriptive (paired cluster bootstrap and exact McNemar), claims stay with the Phase 9 corrected CV test and no paired DeLong is used. Confound (R-24): V0 reads 256-native patches, V1-V5 read the 256→224 bicubic resize, so this comparison also contains the input-size change.

Amendment of D-23 and D-24:

- Randomisation and deletion use the Phase 10 library RNG (cumulative cascade stages seeded seed + stage index; deletion baseline default_rng((seed, q)) shared across slides), not the per-draw scheme first written in 16-CONTEXT D-23/D-24 (user decision 2026-10-19).

Reruns (each recomputed under the same access):

None: the held-out files are those of access 1.

## 11. Limitations

- TCGA-NSCLC is a research cohort, not a clinical screening population; the model is not clinically validated.
- Only FFPE diagnostic slides are used.
- The encoders are ImageNet-trained backbones, not pathology foundation models.
- There is no external test set: the held-out test is site-disjoint inside TCGA-NSCLC.
- Site and scanner effects may remain in the features; the strata tables are descriptive only.
- The held-out test has 30 patients: every interval is wide and the test cannot rank variants.
- Attention weights are an association with the prediction, not an explanation of it; there is no gallery review (the top-k patch gallery is not reviewed by a pathologist) and no localisation accuracy (TCGA DX slides carry no region annotations).
- The temperature comes from pooled out-of-fold logits of the CV fold models and is applied to the refit model as an approximation; it was never fitted on the test.
- V1, V3, V4 and V5 use ConvNeXtV2 features (CC-BY-NC-4.0): the non-commercial restriction propagates to every checkpoint trained on them.
- The paper values are 2-D CT, 4-class numbers; none is comparable with these whole-slide, 2-class results.

## 12. Shortcut review

Not triggered: the deployed variant's held-out ROC-AUC is not above 0.95.

## 13. Disclosure

- test accessed 1 time(s); recomputed 0 time(s).
- The deployed variant was fixed by the pre-registered protocol before the test; no threshold, temperature or hyper-parameter was chosen or fitted on the test slides.
- Prior peeks (D-04): none; no result of a trained model on a test slide existed before this run.

## 14. Provenance

This report is rendered from the JSON files of the run, the paper values file and the Phase 9 stats; the JSON keeps the unrounded values and every number here is rounded to 3 decimals at render time only.

- Code commit: 76dbaafbd174
- Plan sha256: 74321782866f
- Evaluation protocol sha256: bc8594450a82
- CV split sha256: f3f3b5dd45e0
- Test set sha256: 809bb4c70f2f
- Frozen set sha256: 6db0600fd7af
- Access subject sha256: 226dbafcb584
- Members: 6 frozen, 30 fold, 2 seed; bootstrap B = 10000, seed 1337
- Device: cpu; torch threads: 12
- Software: numpy 2.5.3, python 3.12.3, scipy 1.18.1, timm 1.0.30, torch 2.14.0
