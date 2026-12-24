# E1 protocol: is a learned scanner-shift generator better than affine maps?

Written and committed before any result was computed. Changes after that go in "Deviations" at the end, with the reason.
Source of the question and of the go/no-go rule: section 11 (E1) of the proposal "Tổng quát hóa xuyên miền cho phân tích ảnh WSI".

## Data

- SCORPION (Zenodo 16517924, CC BY 4.0): 48 H&E slides, 10 regions each, 5 scanners (AT2, GT450, DP200, P1000, B300), 2,400 aligned
  1024 x 1024 patches. No PLISM in this version: "unseen scanner" means held out *within* SCORPION.
- Each patch gives four non-overlapping 512 px tiles, encoded with frozen Phikon-v2 (the repository's pinned loader and
  preprocessing), 1024-d. The four tiles of a region stay together.

## Splits

- 5 folds **by slide** (seed 42): no slide is in both training and test. Inside each training part, one fifth of the slides (by slide)
  is the inner validation set; every hyper-parameter and the stopping epoch are chosen there, never on test slides.
- **Seen scanners:** pairs of all 5 scanners from training slides.
- **Held-out scanner u (primary):** every pair that involves u is removed from training and from inner validation. For u only
  *unpaired* summary statistics from training slides (mean and standard deviation of its features) may be used.

## Methods (h = source feature, s -> t)

1. identity: h
2. mean shift: h - mean_s + mean_t (unpaired statistics)
3. mean and standard deviation matching (AdaIN; unpaired statistics)
4. paired affine: ridge regression from s to t. Needs pairs, so for a held-out scanner it is replaced by 5.
5. conditional affine: one ridge map from [h, c_s, c_t], fitted on pairs of the training scanners
6. **G** (the proposal): cross-attention over feature chunks, conditioned on c_t; loss = MSE + identity + cosine term

c is the scanner descriptor: the mean and standard deviation statistics, projected on the training scanners' principal directions.

## Metrics, on test slides only

- Fid = mean cosine(G(h_s), h_t). Gain = (Fid - Fid_identity) / (1 - Fid_identity).
- Centred Fid: the same after subtracting the training mean (raw cosine is inflated by the common mean).
- Top-1 retrieval of the true twin among all test-slide tiles of the target scanner.
- Scanner probe AUC: logistic regression, cross-validated by slide, separating mapped features from real target features.
  0.5 means indistinguishable.
- Not measured: whether tumour information survives (SCORPION has no labels).

## Decision rule

- Primary quantity: Fid(G) - Fid(best affine) for held-out scanners, averaged over all 5 held-out scanners and both directions.
  "Best affine" = the better of methods 2, 3 and 5 on this same quantity.
- 95 % interval: bootstrap over the 48 slides (2,000 resamples).
- **GO** if the interval is above 0. Otherwise **NO-GO**: fall back to Direction B (style swap), as the proposal states.
- Results per scanner and per direction are always shown, also when they disagree with the average.

## Deviations

1. Two early runs were discarded. Training in bfloat16 gave intermittent NaN gradients on the laptop GPU (seen with three attention
   settings and two PyTorch versions; the cause inside the GPU stack was not found), so the generator stopped learning early in some
   fits and run 1 (code `7a0520d7`) crashed in fold 0. Changing the attention kernel (`69a57f23`) only made it rarer. Fix: full
   precision, 12 of 12 test runs clean, and an error on any non-finite gradient. The per-method Fid of five fold-0 fits of run 1 had
   been printed and seen before the fix. Methods, grids, splits, metrics and decision rule are unchanged.
2. The first feature file was also wrong and was discarded: converting the whole Phikon-v2 model to 16 bit (`module.half()`) corrupted
   its output (mean cosine 0.93 against the CPU). Features are now extracted in full precision and checked against the CPU before
   they are saved. All numbers seen before this point came from the wrong features and are not used.
3. Tile scale. The 512 px tiles were chosen on the wrong assumption that SCORPION is at 0.25 um/px. The SCORPION paper states 800 um per
   1024 px, i.e. 0.78 um/px, so those tiles reached the encoder at about 1.8 um/px, far from the 0.5 um/px of our pipeline. The
   **primary analysis now uses four 224 px tiles at the native 0.78 um/px** (centres of the four quadrants, no resampling). The change was
   made and committed while the 512 px run was unfinished and before any of its scores was read; that run was stopped. The 512 px
   version is repeated afterwards as a sensitivity analysis and reported whatever it shows. The decision rule applies to the primary one.
