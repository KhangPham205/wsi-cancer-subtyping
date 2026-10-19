# Phase 8 Report: dual-path encoders and cohort features

> Language: English (D-44). Code, API and technical documentation: English.
> Status: complete as of plan 08-17 (skeleton created by plan 08-02; cohort sections by plan 08-03; benchmarks, precision,
> deviations, licence and artefact sections by plan 08-17).
> Committed text carries counts, role labels and measured numbers only. It never carries slide, extraction,
> feature, inference or job ids, slide file names, TCGA barcodes or data paths (R-43).

## Honesty legend

| Label | Meaning |
|-------|---------|
| MEASURED | A number copied from a run that really executed (a JSON result, a printed test runtime, a committed benchmark). Not recomputed, not rounded up. |
| REAL-VERIFIED | A behaviour shown on real data (real slide, real weights, real GPU) by a test or an app run that passed without a skip. |
| E | An estimate or a projection that no run has confirmed. Always named as such, and replaced by a measurement when one exists. |

Role labels used instead of identifiers: `cmu1` is the single real CMU-1 development slide (4524 patches in its
pinned extraction); `tcga_40x_bench_a` is the 40x JPEG TCGA development slide used by the benchmark (12,591 patches);
`tcga_j2k_bench_b` is the 40x J2K TCGA development slide used by the benchmark (8,516 patches).

## Status summary

| Level | Status |
|-------|--------|
| IMPLEMENTED | Two frozen IN-22k dual-path encoders (ConvNeXtV2-T, Swin-T, 768-d each) next to the ResNet-50 baseline, GPU 224 preprocessing, read-once multi-encoder extraction, composite job and API, licence-gated weights CLI, benchmark and cohort CLIs (tests and counts are recorded by plan 08-18, not repeated here) |
| REAL-VERIFIED (R) | Real weights loaded offline (plan 08-01); one extraction job writing three caches from one patch read, through the worker and through the running backend on `cmu1` (plan 08-02); both benchmarks on the RTX 3050 laptop GPU (plan 08-16); features for all 150 cohort slides, dual path, N/N coverage verified torch-free (plan 08-03) |
| MEASURED headline numbers | `cmu1` triple path 123.36 patches/s at 2 workers; TCGA 40x dual path at 4 workers 141.94 (JPEG) and 123.36 (J2K) patches/s; cohort run 150 ok / 0 failed in 3.08 h; 30-minute thermal drift 1.54 % (power cap only); new caches 9.79 GB |
| Observations carried forward | System swap counter rose by 8.4 MiB during the cohort run (cause unattributed, UNVERIFIED); the QC finalisation file has no `.sha256` sidecar (not read by the extraction CLI); one slide per benchmark role and one pass per configuration |
| NOT CLAIMED | **No classification performance and no feature-quality claim is made for any encoder in this phase.** No feature was evaluated, the cohort extraction is label-free (no label enters a feature), and no model was trained on the new features. Equal-or-better than ResNet-50 is not shown and not implied |

## Benchmarks

Two committed, role-labelled benchmark files hold the measurements of this section (REAL-VERIFIED: real slides, real
weights, the RTX 3050 laptop GPU, the production `extract_features_multi` path, no mocks):
`experiments/benchmarks/phase8_multi_encoder_cmu1.json` (measured 2026-10-17T12:48:32Z) and
`experiments/benchmarks/phase8_multi_encoder_tcga40x.json` (measured 2026-10-17T13:24:41Z), schema
`phase8_multi_encoder_benchmark/1.0`. Every figure in the tables below is copied from those two files (MEASURED); a percentage is plain
arithmetic on two copied numbers. Nothing here was re-measured for the report.

### Setup

| Item | Value | Label |
|------|-------|-------|
| Host | 12th Gen Intel(R) Core(TM) i5-12500H, 16 logical CPUs, 16,365,948,928 bytes RAM; NVIDIA GeForce RTX 3050 Laptop GPU (4096 MiB card, torch reports 3761 MiB total) | MEASURED |
| Software | Python 3.12.3, torch 2.14.0+cu130, torchvision 0.29.0+cu130, timm 1.0.30, safetensors 0.8.0, CUDA runtime 13.0, numpy 2.5.3, openslide-python 1.4.6 (library 3.4.1), wsi_ai 0.2.0 | MEASURED |
| Slide `cmu1` | 20x JPEG, 0.499 um/px, 4,524 patches (the single real development slide) | MEASURED |
| Slide `tcga_40x_bench_a` | 40x JPEG, 0.2525 um/px, 12,591 patches; picked by the D-42 rule among 44 development candidates, no relaxation | MEASURED |
| Slide `tcga_j2k_bench_b` | 40x J2K, 0.252 um/px, 8,516 patches; picked strictly among 74 development candidates (never relaxed to JPEG) | MEASURED |
| Per-configuration pass | 768 patches, batch size 32, fp16 autocast for every encoder; 2 workers on `cmu1`, 2 and 4 workers on the TCGA slides | MEASURED |
| Cold or warm reads | `cmu1` configurations are warm (`cold` false). The TCGA configuration passes are cold (`cold` true: first read from disk); the raw read-throughput entries carry both a cold and a warm pass | MEASURED |
| GPU before the run | `cmu1`: 528 MiB used, 0 % utilisation, 42 C. TCGA: 670 MiB used, 0 % utilisation, 50 C | MEASURED |
| GPU lease | used in both runs, wait 0.0 s; hold time 67.99 s (`cmu1`) and 2131.73 s (TCGA, including the 30-minute thermal loop) | MEASURED |
| Sample size | one slide per role, one pass per configuration; run-to-run variance was not measured | MEASURED (limitation) |

**Reference column.** "VISION 7.1 ref" is the research reference (VISION section 7.1, GPU-only, batch 32, random-init
reference implementations; the ConvNeXtV2 reference was a re-implementation, not timm; hardware of that measurement is not
restated here). It is quoted from the `comparison_to_research` block of both files: ResNet-50 529, ConvNeXtV2-T
256, Swin-T 367, dual 140-151, triple 117-118 patches/s. It is a GPU-only
rate; our rates include reading the slide, so the two are not a like-for-like comparison and a difference is not an
encoder-quality statement.

**Memory field labels (D-49).** `Main-process RSS peak` is the main process only (`main_process_peak_rss_mib`, the
extractor's `process_peak_rss_bytes` family) and misses the DataLoader workers entirely. `Process-tree PSS peak` and
`Process-tree RSS peak` sum the main process and all descendants (`wsi_ai.runtime.memory.ProcessTreeMemorySampler`, sampled
every 0.5 s from `/proc`); PSS is the figure the D-43 limit applies to, RSS counts shared pages once per process and is an upper bound.
`System MemAvailable minimum` and `System swap delta` are whole-system values, sampled.

### CMU-1 (`cmu1`, 20x JPEG, 4,524 patches, 2 workers, warm)

| Encoder set | patches/s (MEASURED) | VISION 7.1 ref | `read_wait_share` | Peak VRAM allocated / reserved (MiB) |
|---|---|---|---|---|
| ResNet-50 | 491.84 | 529 | 0.0834 | 501.2 / 638.0 |
| ConvNeXtV2-T | 273.41 | 256 | 0.0413 | 759.3 / 1156.0 |
| Swin-T | 344.3 | 367 | 0.0508 | 658.4 / 1156.0 |
| ConvNeXtV2-T + Swin-T | 159.33 | 140-151 | 0.024 | 759.3 / 1156.0 |
| ResNet-50 + ConvNeXtV2-T + Swin-T | 123.36 | 117-118 | 0.0192 | 759.3 / 1156.0 |

| Encoder set | Process-tree PSS peak (MiB) | Process-tree RSS peak (MiB) | System `MemAvailable` minimum (MiB) | System swap delta (MiB) | Main-process RSS peak (MiB) |
|---|---|---|---|---|---|
| ResNet-50 | 1525.7 | 3420.8 | 5581.1 | 0.0 | 1425.1 |
| ConvNeXtV2-T | 1668.7 | 3819.5 | 5460.3 | 0.0 | 1566.6 |
| Swin-T | 1721.6 | 3974.7 | 5495.3 | 0.0 | 1620.6 |
| ConvNeXtV2-T + Swin-T | 1731.2 | 3983.0 | 5457.4 | -0.0 | 1629.1 |
| ResNet-50 + ConvNeXtV2-T + Swin-T | 1732.5 | 3983.2 | 5459.5 | -0.0 | 1629.5 |

Against the research reference (arithmetic on the MEASURED rates): ResNet-50 -7.0 %, ConvNeXtV2-T +6.8 %,
Swin-T -6.2 %; the dual rate (159.33) is above the reference range (+5.5 % above its upper end) and the triple rate
(123.36) is above its range (+4.5 % above its upper end). So on this slide two single encoders are below the reference and the
combined sets are above it; reading is not the limit on this slide (`read_wait_share` 0.0192 to 0.0834). Peak allocated VRAM of
the triple set is 759.3 MiB (reference 742 MiB at batch 32 plus about 0.3-0.4 GiB CUDA context, from the research reference).

Raw patch reading, no encoder (MEASURED, 768 patches):

| DataLoader workers | patches | seconds | patches/s | cold pass | PSS peak (MiB) |
|---|---|---|---|---|---|
| 0 | 768 | 1.263 | 608.24 | false | 946.5 |
| 2 | 768 | 0.739 | 1039.11 | false | 1058.3 |
| 4 | 768 | 0.477 | 1609.34 | false | 946.4 |

Full cold extraction of the slide through the production multi-encoder path (MEASURED): 4,524 rows loaded once, three caches
written in one pass in 36.529 s (124.31 patches/s, `read_wait_share` 0.0037, peak VRAM allocated 759.3 MiB), cache sizes
18.38 / 13.88 / 13.88 MB (ResNet-50 / ConvNeXtV2-T / Swin-T), and a repeat lookup is a cache hit in 0.0022 s.
ResNet-50 identity parity against the pre-existing Phase 3 cache: `feature_id_equal` true, minimum and mean cosine 1.0 / 1.0 (REAL-VERIFIED). The Phase 3
production ResNet-50 pass on this slide ran at 503.71 patches/s (MEASURED earlier, from its cache manifest, 2 workers);
the 2-worker single-encoder pass above gives 491.84.

### TCGA 40x JPEG slide (`tcga_40x_bench_a`, 12,591 patches, cold passes)

| Encoder set | Workers | patches/s (MEASURED) | VISION 7.1 ref | `read_wait_share` | Peak VRAM allocated / reserved (MiB) |
|---|---|---|---|---|---|
| ResNet-50 | 2 | 173.41 | 529 | 0.6679 | 501.2 / 638.0 |
| ConvNeXtV2-T | 2 | 177.36 | 256 | 0.3565 | 759.3 / 1156.0 |
| Swin-T | 2 | 180.12 | 367 | 0.4984 | 658.4 / 1156.0 |
| ConvNeXtV2-T + Swin-T | 2 | 148.68 | 140-151 | 0.084 | 759.3 / 1156.0 |
| ResNet-50 + ConvNeXtV2-T + Swin-T | 2 | 107.34 | 117-118 | 0.0582 | 759.3 / 1156.0 |
| ResNet-50 | 4 | 270.74 | 529 | 0.4498 | 509.3 / 1156.0 |
| ConvNeXtV2-T | 4 | 221.94 | 256 | 0.1846 | 759.3 / 1156.0 |
| Swin-T | 4 | 259.21 | 367 | 0.279 | 658.4 / 1156.0 |
| ConvNeXtV2-T + Swin-T | 4 | 141.94 | 140-151 | 0.096 | 759.3 / 1156.0 |
| ResNet-50 + ConvNeXtV2-T + Swin-T | 4 | 99.91 | 117-118 | 0.0723 | 759.3 / 1156.0 |

| Encoder set | Workers | Process-tree PSS peak (MiB) | Process-tree RSS peak (MiB) | System `MemAvailable` minimum (MiB) | System swap delta (MiB) | Main-process RSS peak (MiB) |
|---|---|---|---|---|---|---|
| ResNet-50 | 2 | 1532.9 | 3413.8 | 5445.0 | 0.0 | 1427.0 |
| ConvNeXtV2-T | 2 | 1672.8 | 3807.7 | 5402.1 | -0.1 | 1569.4 |
| Swin-T | 2 | 1733.5 | 3970.0 | 5364.3 | -0.0 | 1625.7 |
| ConvNeXtV2-T + Swin-T | 2 | 1747.6 | 3987.2 | 5303.7 | 67.0 | 1643.3 |
| ResNet-50 + ConvNeXtV2-T + Swin-T | 2 | 1756.4 | 3995.2 | 5315.5 | 60.9 | 1651.3 |
| ResNet-50 | 4 | 1863.4 | 6344.7 | 5268.9 | -0.5 | 1652.3 |
| ConvNeXtV2-T | 4 | 1876.1 | 6350.8 | 5282.6 | 92.3 | 1660.3 |
| Swin-T | 4 | 1873.8 | 6353.0 | 5300.4 | 37.4 | 1660.6 |
| ConvNeXtV2-T + Swin-T | 4 | 1889.7 | 6368.5 | 5361.7 | -0.0 | 1676.6 |
| ResNet-50 + ConvNeXtV2-T + Swin-T | 4 | 1889.5 | 6368.0 | 5391.2 | -0.2 | 1676.7 |

Against the research reference (arithmetic on MEASURED rates): at 2 workers ResNet-50 -67.2 %, ConvNeXtV2-T -30.7 %,
Swin-T -50.9 %; the dual rate (148.68) lies inside the reference range, the triple rate (107.34) is
-8.3 % against the lower end of its range. At 4 workers the single-encoder rates rise (ResNet-50 270.74, ConvNeXtV2-T 221.94, Swin-T 259.21)
but the dual rate does not (141.94 against 148.68 at 2 workers) and the triple rate falls (99.91 against 107.34); for the combined sets
the read wait share is small (dual 0.084 at 2 workers, 0.096 at 4), consistent with an encode-limited rate, and the cause of the lower 4-worker figure is not
attributed (UNVERIFIED; each pass is single and cold). The single-encoder passes are partly read-bound (`read_wait_share` 0.3565 to 0.6679 at 2 workers), so their rates partly show the reading, not the encoders.

Raw patch reading, no encoder (MEASURED, 768 patches):

| DataLoader workers | patches | seconds | patches/s | cold pass | PSS peak (MiB) |
|---|---|---|---|---|---|
| 0 | 768 | 8.33 | 92.2 | true | 949.1 |
| 0 | 768 | 8.388 | 91.56 | false | 949.2 |
| 2 | 768 | 3.947 | 194.59 | true | 1066.3 |
| 2 | 768 | 3.859 | 199.03 | false | 1065.5 |
| 4 | 768 | 2.335 | 328.9 | true | 1179.4 |
| 4 | 768 | 2.23 | 344.39 | false | 1180.2 |

Full cold extraction of this slide through the production path (MEASURED): 12,591 rows, three caches in one pass in 111.18 s
(113.39 patches/s, `read_wait_share` 0.0048, peak VRAM allocated 759.3 MiB), cache sizes 51.0 / 38.5 / 38.5 MB,
cache hit 0.0021 s. ResNet-50 identity parity: `feature_id_equal` true, minimum and mean cosine 1.0 / 1.0 (REAL-VERIFIED).

### TCGA 40x J2K slide (`tcga_j2k_bench_b`, 8,516 patches, cold passes)

This slide is required by the session ruling (a J2K slide is measured as well, never replaced by a JPEG slide) because 81 of
the 150 cohort slides are J2K. Raw reads and the five encoder sets at 2 and 4 workers were measured here; no full extraction or thermal loop was run on this slide.

| Encoder set | Workers | patches/s (MEASURED) | VISION 7.1 ref | `read_wait_share` | Peak VRAM allocated / reserved (MiB) |
|---|---|---|---|---|---|
| ResNet-50 | 2 | 84.87 | 529 | 0.8417 | 509.3 / 1434.0 |
| ConvNeXtV2-T | 2 | 82.01 | 256 | 0.71 | 759.3 / 1434.0 |
| Swin-T | 2 | 81.07 | 367 | 0.7787 | 657.9 / 1434.0 |
| ConvNeXtV2-T + Swin-T | 2 | 79.3 | 140-151 | 0.515 | 759.3 / 1434.0 |
| ResNet-50 + ConvNeXtV2-T + Swin-T | 2 | 78.46 | 117-118 | 0.3772 | 759.3 / 1434.0 |
| ResNet-50 | 4 | 133.57 | 529 | 0.7502 | 509.3 / 1434.0 |
| ConvNeXtV2-T | 4 | 123.19 | 256 | 0.563 | 759.3 / 1434.0 |
| Swin-T | 4 | 129.77 | 367 | 0.6437 | 657.9 / 1434.0 |
| ConvNeXtV2-T + Swin-T | 4 | 123.36 | 140-151 | 0.2414 | 759.3 / 1434.0 |
| ResNet-50 + ConvNeXtV2-T + Swin-T | 4 | 108.85 | 117-118 | 0.1321 | 759.3 / 1434.0 |

| Encoder set | Workers | Process-tree PSS peak (MiB) | Process-tree RSS peak (MiB) | System `MemAvailable` minimum (MiB) | System swap delta (MiB) | Main-process RSS peak (MiB) |
|---|---|---|---|---|---|---|
| ResNet-50 | 2 | 1901.0 | 4349.5 | 5458.8 | -0.0 | 2069.4 |
| ConvNeXtV2-T | 2 | 1899.9 | 4349.6 | 5498.8 | 0.0 | 2069.4 |
| Swin-T | 2 | 1895.1 | 4349.1 | 5497.1 | 0.0 | 2069.4 |
| ConvNeXtV2-T + Swin-T | 2 | 1899.7 | 4355.0 | 5496.2 | -0.1 | 2069.4 |
| ResNet-50 + ConvNeXtV2-T + Swin-T | 2 | 1900.1 | 4352.3 | 5519.0 | -0.0 | 2069.4 |
| ResNet-50 | 4 | 2008.1 | 6910.5 | 5373.3 | 0.0 | 2069.4 |
| ConvNeXtV2-T | 4 | 2003.7 | 6915.1 | 5383.3 | 0.0 | 2069.4 |
| Swin-T | 4 | 2009.0 | 6910.4 | 5380.2 | -0.0 | 2069.4 |
| ConvNeXtV2-T + Swin-T | 4 | 2007.8 | 6910.5 | 5348.5 | -0.0 | 2069.4 |
| ResNet-50 + ConvNeXtV2-T + Swin-T | 4 | 2006.2 | 6910.4 | 5364.3 | 0.0 | 2069.4 |

Against the research reference (arithmetic on MEASURED rates): at 2 workers every set is far below it (dual -43.4 %, triple -32.9 % against the lower ends of the ranges);
at 4 workers dual 123.36 is -11.9 % and triple 108.85 is -7.0 % against the lower ends. J2K reading is the bottleneck: the dual
`read_wait_share` is 0.515 at 2 workers and 0.2414 at 4, and the raw read rate is about 79.84 patches/s at 2 workers and 143.47 at 4 (warm).
At 4 workers the J2K dual rate is -13.1 % against the JPEG slide.

Raw patch reading, no encoder (MEASURED, 768 patches):

| DataLoader workers | patches | seconds | patches/s | cold pass | PSS peak (MiB) |
|---|---|---|---|---|---|
| 2 | 768 | 9.646 | 79.62 | true | 1877.5 |
| 2 | 768 | 9.619 | 79.84 | false | 1883.1 |
| 4 | 768 | 5.455 | 140.8 | true | 1992.0 |
| 4 | 768 | 5.353 | 143.47 | false | 1984.6 |

### Thermal behaviour (MEASURED, JPEG slide)

`--thermal-minutes 30` looped the dual configuration (ConvNeXtV2-T + Swin-T, 2 workers, batch 32, per the benchmark code) over every row of the JPEG slide
for 30 minutes with 60 samples every 30 s, on AC power with the `performance` power profile (`ac_online` true).

| Quantity | Value | Label |
|----------|-------|-------|
| Rate, first 5 minutes / last 5 minutes | 160.6 / 158.12 patches/s | MEASURED |
| `drift_pct` | 1.54 % | MEASURED |
| Per-sample rate, minimum to maximum | 155.77 to 162.15 patches/s | MEASURED |
| GPU temperature, minimum to maximum | 78 to 82 C | MEASURED |
| SM clock, minimum to maximum | 1792 to 1890 MHz | MEASURED |
| Board power, minimum to maximum | 76.87 to 80.01 W | MEASURED |
| `clocks_event_reasons_active` | `0x0000000000000004` (software power cap) in all 60 samples | MEASURED |
| `hw_thermal_slowdown` / `sw_thermal_slowdown` | false in all 60 samples | MEASURED |
| Maximum per-window `read_wait_share` | 0.0373 | MEASURED |

No thermal-slowdown flag was set in any sample and the only active clock event reason was the software power cap, so the
1.54 % drift is not a sign of thermal throttling. The loop was recorded for the 2-worker dual configuration on a JPEG slide only; the thermal behaviour of the 4-worker run on the
cohort (including the J2K slides) was not sampled (no thermal data exists for the 3.08 h cohort run).

### D-43 evidence: worker rule and memory limits (MEASURED)

The worker rule of the cohort run (plan 08-03) reads these benchmark values. All four conditions held, so it chose 4 workers; the J2K slide is the binding evidence (the JPEG slide alone, 0.084, would not have justified it).

| Condition (D-43, F-05 swap reading) | JPEG slide | J2K slide | Limit |
|---|---|---|---|
| Dual `read_wait_share` at 2 workers | 0.084 | 0.515 | above 0.10 selects 4 workers |
| Dual at 4 workers, `system_mem_available_min_mib` | 5361.7 | 5348.5 | at least 1024 |
| Dual at 4 workers, `process_tree_peak_pss_mib` | 1889.7 | 2007.8 | at most 3584 |
| Dual at 4 workers, `swap_used_delta_mib` | -0.0 | -0.0 | at most 0 |

The main-process RSS peak plays no part in the rule (dual at 4 workers: 1676.6 MiB on the JPEG slide, 2069.4 MiB on the J2K slide).
Positive whole-system swap deltas were also sampled in other configurations: JPEG slide, 2 workers, dual 67.0 MiB and triple 60.9 MiB; 4 workers,
ConvNeXtV2-T alone 92.3 MiB and Swin-T alone 37.4 MiB. The rule does not read those rows, the counter is system-wide, and
the cause is not attributed (UNVERIFIED); the cohort run later saw a +8.4 MiB system swap delta (see "Cohort extraction run").

### Cohort projection from the benchmark (E, then replaced by a measurement)

| Item | Value | Label |
|------|-------|-------|
| Cohort patches | 1,534,322 (JPEG 747,552, J2K 786,770) | MEASURED (counts from the pinned registry) |
| Dual rate used at 4 workers | JPEG 141.94, J2K 123.36 patches/s | MEASURED |
| `projected_hours_dual` | 3.23 h, `split_across_nights` false | E (projection) |
| Measured wall time of the cohort run | 3.08 h (11078.9 s), see "Cohort extraction run" | MEASURED |

Estimates replaced by measurements: the pre-benchmark estimate of a cold triple pass on `cmu1` (about 40 s, E) is replaced by 36.529 s; the pre-benchmark
cohort estimate (about 2.9 h plus 10-30 % for 40x reads and thermal effects, E) is replaced by the 3.23 h projection and then by the measured 3.08 h.

## Cohort parameters

The cohort run parameters were computed by `cohort_parameters()` from the committed TCGA 40x benchmark
(`experiments/benchmarks/phase8_multi_encoder_tcga40x.json`, REAL-VERIFIED, role labels only) under the D-43 worker
rule, and approved by the user at the blocking checkpoint of plan 08-03 before any extraction started
(2026-10-17, reply "executor").

| Parameter | Value | Label |
|-----------|-------|-------|
| `num_workers` | 4 | MEASURED (rule outcome) |
| Rule applied | D-43 with `swap_used_delta_mib <= 0` (F-05) | |
| `read_wait_share` at 2 workers, JPEG slide (threshold > 0.10) | 0.084 | MEASURED |
| `read_wait_share` at 2 workers, J2K slide (threshold > 0.10) | 0.515 | MEASURED |
| Memory limits kept at 4 workers, JPEG slide | true | MEASURED |
| Memory limits kept at 4 workers, J2K slide | true | MEASURED |
| Dual-path rate at 4 workers, JPEG slide | 141.94 patches/s | MEASURED |
| Dual-path rate at 4 workers, J2K slide | 123.36 patches/s | MEASURED |
| `projected_hours_dual` | 3.23 h (1,534,322 patches) | E (projection, replaced by the measurement in the next section) |
| `split_across_nights` | false (3.23 h is not above 8.0 h) | |
| Batch size / precision / partition | 32 / `auto` (fp16 autocast, D-18) / `all` | |

The 4-worker choice rests on the J2K slide (read wait 0.515 at 2 workers, above the 0.10 threshold) with every
4-worker dual configuration inside the three D-49 memory limits (`system_mem_available_min_mib >= 1024`,
`process_tree_peak_pss_mib <= 3584`, `swap_used_delta_mib <= 0`). The JPEG slide alone (0.084) would not have
justified it; the rule needs all conditions, and the J2K slide is the binding evidence because 81 of the 150
cohort slides are J2K.

**Preconditions checked before the checkpoint (all passed).** Weights of the three encoders present
(ConvNeXtV2-T with its sha-bound CC-BY-NC-4.0 acceptance record), 365 GB free disk (at least 20 GB needed, about
9.4 GB expected), registry and split sidecars matching, QC finalization complete for 150 of 150 selected slides
(150 verified, 0 unreviewed, 0 pending replacements), no GPU lease holder, no GPU compute process, no Ollama model
resident. Observation: the QC finalization file has no `.sha256` sidecar; the extraction CLI does not read it, so
nothing depended on one.

**Smoke test (REAL-VERIFIED, 2 slides, before the full run).** Command 5a with `--limit 2` exited 0 (2 ok,
0 failed, 72.0 s; both slides gained ConvNeXtV2-T and Swin-T caches, the ResNet-50 caches were hits). Command 5b
(`--verify-only`) against a throw-away registry exited 6 with exactly 2 slides ok and 148 missing, 0 misaligned,
which shows the torch-free verify path detects missing coverage on real data. Artifacts (git-ignored):
`features_tcga_nsclc_v1_smoke_prepare_report` sha256
`1572cfef5828e2bac373dd1361a3552d1719d0b884050db3419cb06d43b3237c`.

## Cohort extraction run

The full run was command 5a (three `--encoder-id`, `--partition all`, the pinned Phase 7 extraction registry and the
frozen split, batch 32, precision `auto`, 4 workers, `--gpu-lease on`), started by the executor in the background on
the main checkout after the user's approval and finished in one attempt. Verification was the separate torch-free
command 5b (`--verify-only`, no lease, no device, no torch). Every number below is MEASURED from the run reports unless
marked E.

| Measurement | Value | Label |
|-------------|-------|-------|
| Slides ok / failed (prepare report) | 150 ok / 0 failed (120 dev, 30 test) | MEASURED |
| Coverage verdict, command 5b | exit 0, `n_ok` 150 of `n_slides` 150, `n_missing` 0, `n_misaligned` 0 | REAL-VERIFIED |
| Wall time of the prepare run | 11078.9 s (3.08 h) | MEASURED |
| Projection from the benchmark | 3.23 h (11628 s); measured run was 4.7 % below | E vs MEASURED |
| GPU lease hold time | 11078.771 s; wait for the lease 0.0 s; no Ollama model had to be unloaded | MEASURED |
| Slides computed in the full run | 148 (the 2 smoke slides were cache hits); ResNet-50 caches were hits for all 150 | MEASURED |
| Patches encoded in the full run (148 slides) | 1,526,741 (cohort total 1,534,322 patches) | MEASURED |
| Overall dual-path rate (patches / wall time) | 137.81 patches/s | MEASURED |
| Per-slide rate (148 slides) | median 138.7, minimum 69.1, maximum 160.1 patches/s | MEASURED |
| Mean read-wait share per slide (148 slides) | 0.093 | MEASURED |
| Encode seconds, ConvNeXtV2-T (fp16 autocast), summed over 148 slides | 5509.5 s | MEASURED |
| Encode seconds, Swin-T (fp16 autocast), summed over 148 slides | 4242.2 s | MEASURED |
| Workers / batch / precision used | 4 / 32 / `auto` (fp16 autocast for both new encoders, D-18) | MEASURED |
| Device | CUDA, RTX 3050 Laptop GPU, GPU headroom 3.14 GiB free before the run (2 GiB required) | MEASURED |
| Peak GPU memory allocated in one slide pass (maximum) | 759.3 MiB | MEASURED |

The ResNet-50 encode seconds stored in the per-slide rows come from the Phase 7 caches that were reused, so they are
not a cost of this run and are not summed here. The two smoke slides' ConvNeXtV2-T and Swin-T encode seconds are
likewise left out of the sums above.

**Run-level memory aggregate (D-49), labelled by what it measures.**

| Quantity | Value | What it covers |
|----------|-------|----------------|
| `process_tree_peak_pss_mib` | 1924.3 MiB | process tree (main process plus the 4 workers), proportional set size, the figure the D-43 limit of 3584 MiB applies to |
| `process_tree_peak_rss_mib` | 6417.7 MiB | process tree, resident set size; it counts shared pages once per process and is not comparable to the PSS limit |
| Maximum per-slide `process_peak_rss_bytes` | 1663.7 MiB | main process only; plays no part in the D-43 decision |
| `system_mem_available_min_mib` | 4308.2 MiB | whole system (limit 1024 MiB) |
| `gpu_used_peak_mib` | 1885 MiB | whole GPU, sampled (4096 MiB card) |
| `swap_used_delta_mib` | +8.4 MiB | whole system, sampled |

Observation, not a pass: the D-43 swap criterion (`swap_used_delta_mib <= 0`) was the gate on the benchmark that chose
4 workers. During this run the system swap counter rose by 8.4 MiB. The swap was already almost full when the run
started (about 4.0 GiB of the 4.0 GiB swap area in use, taken by other processes, as read from `free` before the smoke test), the counter is system-wide and the
cause is not attributed (UNVERIFIED). The other two limits held with a wide margin (available memory minimum
4308 MiB against 1024 MiB; PSS 1924 MiB against 3584 MiB), and no slide failed, so the run is reported as complete.

**Artifacts (git-ignored, cited by logical name and sha256):**

| `artifact_ref` logical name | sha256 |
|-----------------------------|--------|
| `features_tcga_nsclc_v1_prepare_report` | `77b56f2e3bdfa9226883a4a5cb64edb1c8c42bdadd6ff90294234677b243d5bd` |
| `features_tcga_nsclc_v1_verify_report` | `0399a272f1f56cc644de62ef5cc7868ea08dbaa62dd2a3fb4fdd7306cfb0862e` |
| `features_tcga_nsclc_v1_failures` | `37517e5f3dc66819f61f5a7bb8ace1921282415f10551d2defa5c3eb0985b570` |
| `cohort_features_v1` | `487507e63ea63cee0fa2accc2196f01e72f1e61cd2dbb75b24d8e4a45e44521d` |

`cohort_features_v1` has a matching `.sha256` sidecar (the sidecar digest equals the file digest, checked) and
carries the `cohort-features/1.0` N/N coverage registry that Phase 9 plan 09-03 reads. Test-slide features were
extracted label-free; no label was read and nothing was evaluated, so this section makes no classification claim.

## Failures during the run and their resolution

None (MEASURED). The full 5a run ended with 150 ok and 0 failed in its first attempt, so no rerun was needed and
no slide was routed through the `--slide-ids` / `--precision fp32` path. `failures.json` is an empty list at close
(logical name `features_tcga_nsclc_v1_failures`, sha256 above), and command 5b exited 0.

| error_code | partition | count | resolution |
|------------|-----------|-------|------------|
| none | none | 0 | not applicable |

Transient conditions checked and not seen: `gpu_busy` (lease wait 0.0 s), CUDA out-of-memory, non-finite embeddings,
`manifest_mismatch` / `manifest_missing`, and low disk.

## Precision decision

**Decision (MEASURED evidence): fp16 autocast for both new encoders (and for ResNet-50, unchanged).** The default precision
stays `auto`, which means fp16 autocast on CUDA; `auto_precision` stays `None` on both new encoder specs, so no bf16 or fp32
fallback was needed and no conditional precision ADR was written. The gate (D-18) is a minimum per-patch cosine of at least
0.999 between the fp16 and the fp32 embedding of the same encoder on at least 256 real patches. Precision is runtime-only
(ADR-19): it is not part of the feature identity, and the cohort run recorded fp16 autocast for both new encoders.

| Evidence | Rows | ResNet-50 min / mean cosine | ConvNeXtV2-T min / mean cosine | Swin-T min / mean cosine | Label |
|----------|------|------------------------------|---------------------------------|---------------------------|-------|
| Plan 08-01 real-weight test on `cmu1` (`test_fp16_matches_fp32_on_real_cmu1_patches`) | 256 | not part of that test | 0.999968 / 0.999997 | 0.999956 / 0.999998 | REAL-VERIFIED |
| CMU-1 benchmark (`precision_parity`, seeded rows) | 256 | 0.999989 / 1.0 | 0.999968 / 0.999998 | 0.999905 / 0.999998 | MEASURED |
| TCGA 40x JPEG slide benchmark (`precision_parity`, seeded rows) | 256 | 0.999994 / 1.0 | 0.99999 / 0.999998 | 0.999921 / 0.999997 | MEASURED |

Every row passes the 0.999 gate (`passes` true in both benchmark files). The lowest value over all rows and encoders is
0.999905 (Swin-T, CMU-1 benchmark); the Swin-T minimum differs between the three row samples (0.999956, 0.999905, 0.999921),
so it depends on which rows are drawn, and all three are above the gate. The earlier shorthand "0.99997 and 0.99996" for the
08-01 test is these 0.999968 and 0.999956 rounded.

Related checks on the preprocessing (REAL-VERIFIED, plan 08-01 and the benchmarks): the GPU resize equals the CPU resize within
an absolute tolerance of 1e-4 on 16 real rows, and the ResNet-50 feature identity produced by the multi-encoder path equals the
pre-existing Phase 3 identity (`feature_id_equal` true, minimum cosine 1.0 in both benchmark files; the cohort run reused
the ResNet-50 caches unchanged for all 150 slides).

What this decision does not show: the cosine compares one encoder's two precisions with each other. It says the fp16
shortcut does not move the embeddings noticeably; it says nothing about how useful the embeddings are.

## Storage

Measured by the `cohort_features_v1` registry (`summary.bytes_by_encoder`, MEASURED, 150 slides, one cache per
encoder per slide):

| Encoder | Cache bytes | Approximate size |
|---------|-------------|------------------|
| ResNet-50 truncated (1024-d, reused from Phase 7) | 6,487,755,486 | 6.04 GiB |
| ConvNeXtV2-T (768-d, new in this run) | 4,897,445,491 | 4.56 GiB |
| Swin-T (768-d, new in this run) | 4,897,438,884 | 4.56 GiB |
| New in this run (ConvNeXtV2-T + Swin-T) | 9,794,884,375 | 9.12 GiB |

The new caches total 9.79 GB decimal (9.12 GiB), about 4 % above the 9.4 GB estimated before the run (E). Free disk before the run was 365 GB. The
caches live in the git-ignored processed directory; nothing is committed.

## 08-02 SC2 worker test (REAL-VERIFIED)

ROADMAP success criterion 2 (one extraction job writes all encoders from a single patch read) was run on real
weights and a real GPU through the worker job function, writing into a temporary processed directory so that no
real cache was touched.

- **Test:** `test_real_worker_multi_encoder_extraction_end_to_end` in `src/ai/tests/test_worker.py`. Result:
  1 passed, 0 skipped (the real-weight, real-encoder and CUDA guards were all satisfied).
- **Slide role:** `cmu1`, extraction of 4524 patches.
- **One read, three caches:** a single `feature_extraction` job loaded the 4524 patch rows once
  (`rows_loaded` 4524, `shared_read` true) and wrote three caches in that one pass; `written_encoder_ids` lists
  the three encoders in request order, `cache_hit_encoder_ids` is empty (fresh temporary directory), and the three
  caches share one extraction identity. Embedding dimensions were 1024 (ResNet-50 truncated), 768 (ConvNeXtV2-T)
  and 768 (Swin-T).
- **ResNet identity unchanged:** the ResNet-50 cache id produced by the multi-encoder path is equal to the id
  already pinned for cmu1 (compared in the test; the value is deliberately not written here).
- **Loading-encoder progress:** exactly one `loading_encoder` event, positioned at 0 of 4524 patches.

| Measurement (MEASURED) | Value |
|------------------------|-------|
| Patch rows loaded (once) | 4524 |
| Job pass wall time (`runtime_seconds`) | 36.632 s |
| Job throughput (`patches_per_second`) | 123.5 patches/s |
| Shared preprocess time (`preprocess_seconds`) | 0.659 s |
| Encode seconds, ResNet-50 truncated (fp16 autocast) | 8.246 s |
| Encode seconds, ConvNeXtV2-T (fp16 autocast) | 15.519 s |
| Encode seconds, Swin-T (fp16 autocast) | 11.853 s |
| Whole pytest wall time (includes model loads and setup) | about 41 s |

The three per-encoder encode times plus the shared preprocess time sum to 36.3 s of the 36.6 s pass. The loader-wait
share was not recorded in this test and is therefore not claimed here (it is measured in the benchmark plans).
Numbers come from the test's printed runtime (`multi_encoder_pass` and each cache manifest's `runtime`).

## 08-02 CMU-1 app run (REAL-VERIFIED)

The composite request was sent through the running backend (uvicorn, dispatcher and worker enabled, defaults
for all `WSI_*` settings, real GPU, no mocks) for the real slide `cmu1`, and the backend was stopped afterwards.

**Preconditions (HTTP 200 on `GET /api/encoders`):** all three encoders `available` true; ConvNeXtV2-T shows
`license_requires_acceptance` true and `license_accepted` true (CC-BY-NC-4.0); Swin-T (MIT) and ResNet-50 (BSD-3)
need no acceptance. Before the run `GET /api/slides/<cmu1>/features` listed exactly one cache (ResNet-50, 1024-d,
4524 patches, written on 2026-09-23).

| Step | HTTP status | Observed (MEASURED / REAL-VERIFIED) |
|------|-------------|-------------------------------------|
| `GET /api/encoders` | 200 | 3 encoders available; licence fields as above |
| `GET /api/slides/<cmu1>/features` (before) | 200 | 1 cache (ResNet-50) |
| `POST /api/slides/<cmu1>/features/extract` with the pinned extraction and `encoder_ids` = ResNet-50, ConvNeXtV2-T, Swin-T | 202 | one job, status `queued`; the response already carried the existing ResNet-50 cache in `caches` |
| `GET /api/jobs/<job>` polled to the end | 200 | `completed`, `error_code` null, progress 4524 of 4524 |
| `GET /api/slides/<cmu1>/features` (after) | 200 | 3 caches, one distinct extraction identity, all 4524 patches |

**Cache-hit semantics (REAL-VERIFIED).** The ResNet-50 part was a cache hit at submission: the composite request
created ONE job for the missing parts only (ENC-03: one job, composite dedup key), so the job result lists two
encoders and `cache_hits` is `[false, false]` for ConvNeXtV2-T and Swin-T. The ResNet-50 cache was not
re-encoded: its feature id equals the pinned cmu1 id and its manifest `created_at` is unchanged (2026-09-23),
and its runtime block still shows the original 8.981 s pass. The plan text expected a three-entry
`cache_hits` with the ResNet-50 entry true; the implemented API reports hits on the submit response
(the pre-existing cache is returned in `caches`) and keeps the job result to the parts it actually computed.

**Job result (MEASURED).**

| Measurement | Value |
|-------------|-------|
| Job started to finished (job store timestamps) | 32 s (client-observed submit to completed: 34.1 s) |
| Pass wall time (`runtime_seconds`) | 29.41 s |
| Pass throughput | 153.83 patches/s |
| Patch rows loaded (once, shared) | 4524 (`shared_read` true) |
| Shared preprocess time | 0.504 s |
| Main-process wait for data | 0.141 s |
| Encode seconds, ConvNeXtV2-T (fp16 autocast) | 16.43 s |
| Encode seconds, Swin-T (fp16 autocast) | 11.855 s |
| Peak GPU memory allocated in the pass | 729.1 MiB (ResNet-50 alone, original pass: 281.0 MiB) |
| Caches written / dimension | 2 new, 768-d each |

Read wait was 0.141 s of a 29.41 s pass (0.5 %), so the single patch read is not the bottleneck for two encoders.
The pass is faster here (29.41 s for two encoders) than the 36.632 s three-encoder pass in the SC2 test above
because ResNet-50 was not recomputed (its 8.246 s encode time in that test is of the same size as the 7.2 s
difference; run-to-run variation of the other two encoders is not separated out).

**After the run.** The backend process was terminated (port 8000 free, connection refused) and the GPU lease
reported `held: false`. The three caches live under the git-ignored processed directory; `git status --porcelain
data/` shows nothing.

**UI note.** The AnalysisPanel shows only the default encoder row for this slide because no dual-path model is
registered yet; the multi-row rendering is covered by vitest.

## Paper deviations kept

The dual-path design follows the AGDPF-Net paper (two frozen ImageNet branches, ConvNeXtV2 and Swin Transformer, global
average pooling) re-implemented on WSI patches. These are the deviations that remain in force; none of them has been evaluated
in this phase.

| Id | Paper | This project | Label |
|----|-------|--------------|-------|
| P1 | CT image classification | WSI patches: one 768-d embedding per patch and per encoder on one shared patch grid; the slide-level task is multiple-instance learning (Phase 9) | design |
| P5 | Image augmentation in the paper's pipeline | No augmentation and no stain normalisation for the cached features (VISION section 3) | design |
| GAP | A flattened Swin feature map | Global average pooling to 768-d per branch (ConvNeXtV2: GAP plus head LayerNorm; Swin: final LayerNorm, then GAP). The flattened map would be 37,632-d, about 113 GB in fp16 for the cohort, a 9.6 M-parameter first layer and orientation-sensitive (VISION section 4) | E for the 113 GB figure |
| Resize | Same 224 x 224 ImageNet-normalised input to both branches | The 256 px Phase 2 patch is resized to 224 on the GPU with bicubic interpolation and antialiasing, at an effective 0.571 um/px (0.5 um/px x 256/224); no centre crop (the full field of view is kept); no stain normalisation. The double resample (Phase 2 Lanczos, then bicubic) and the missing re-quantisation to uint8 after the resize are accepted | design |
| Resolution confound | n/a | ResNet-50 stays at 256 px native, so V0 versus V1 to V4 differs in input resolution as well as in encoder; this is a documented confound between V0 and V1 to V4, not one within V1 to V4 | design |
| Sizes and tags | Not named in the paper | Tiny size and the matched IN-22k to IN-1k fine-tuned pair were chosen for a clean ablation (ConvNeXtV2-T `fcmae_ft_in22k_in1k`, Swin-T `ms_in22k_ft_in1k`). That the paper used Tiny is **UNVERIFIED**. timm's default Swin tag (`ms_in1k`) is not used | design, UNVERIFIED |
| Frozen Swin | Not stated | Swin is frozen, like ConvNeXtV2 and ResNet-50 | design |
| Not pathology models | n/a | All three encoders are ImageNet engineering baselines, not pathology foundation models | design |

The research reference rates in the benchmark tables come from random-initialisation reference implementations (the ConvNeXtV2
one a re-implementation, not timm), so they test speed only, never weights or quality.

## Licence

| Encoder | Licence | Consequence |
|---------|---------|-------------|
| ConvNeXtV2-T (`convnextv2_tiny_in22k_imagenet`) | CC-BY-NC-4.0 (Meta ConvNeXt-V2 weights, non-commercial use only) | Loading is gated: the weights are `available` only while a sha-bound acceptance record exists. The record (git-ignored) was written after the user's own reply "non-commercial use only" (2026-10-17, plan 08-01) |
| Swin-T (`swin_tiny_in22k_imagenet`) | MIT (Microsoft Swin Transformer weights via timm) | none |
| ResNet-50 truncated (`resnet50_trunc_imagenet`) | BSD-3-Clause (torchvision) | none |

**CC-BY-NC propagation.** Every checkpoint trained on ConvNeXtV2-T features inherits the non-commercial restriction. That covers
the dual-path variants V1 and V3 to V5 of Phase 9 (V0 is ResNet-50 only). The restriction is shown in the encoder spec, in
`GET /api/encoders` (`license_requires_acceptance`, `license_accepted`), and in the AnalysisPanel as a non-commercial licence
badge next to the encoder; it is to be carried into the model card and the PDF report in later phases.

## Artefacts

**Committed files.**

| Path | Content |
|------|---------|
| `experiments/benchmarks/phase8_multi_encoder_cmu1.json` | CMU-1 multi-encoder benchmark, role labels and aggregates, REAL-VERIFIED |
| `experiments/benchmarks/phase8_multi_encoder_tcga40x.json` | TCGA 40x JPEG and required J2K benchmark with the 30-minute thermal block and the cohort projection, REAL-VERIFIED |
| `src/ai/tests/data/encoder_golden.json` | Numbers-only golden embeddings of the two new encoders (plan 08-01) |
| `docs/phase8-report.md` | This report |

**Git-ignored files, cited by logical name and sha256 only** (the digests were re-computed from the files at the time of writing and
equal the references inside the committed benchmark JSON files and the cohort sections above):

| `artifact_ref` logical name | sha256 |
|-----------------------------|--------|
| `phase8_bench_ids_cmu1` | `395096931b83d3725d82dda351a64bbca4e8aa42ebb128fc602f2897d97279a0` |
| `phase8_bench_ids_tcga_40x_bench_a` | `bbc038f4ab00c41ab1aa674b1226294cb3ac9bb88f949faa351d894c2cbf9c2c` |
| `phase8_bench_ids_tcga_j2k_bench_b` | `839c5d2b67a7590415dd9470db860ea4eeb9acc3017ba7f90c71bb0c7a1ccaf2` |
| `cv_split_v1` (input of the TCGA benchmark) | `f3f3b5dd45e07e779da810e3d54a99971acddfdb7ffebaf7b1097ecb6a80fec5` |
| `cohort_extractions_v1` (input of the TCGA benchmark) | `831e48e831dfa80c0a2fdbc9460c702d2d08f97077ab71244858a5b4b3a5f58c` |
| `features_tcga_nsclc_v1_prepare_report` | `77b56f2e3bdfa9226883a4a5cb64edb1c8c42bdadd6ff90294234677b243d5bd` |
| `features_tcga_nsclc_v1_verify_report` | `0399a272f1f56cc644de62ef5cc7868ea08dbaa62dd2a3fb4fdd7306cfb0862e` |
| `features_tcga_nsclc_v1_failures` | `37517e5f3dc66819f61f5a7bb8ace1921282415f10551d2defa5c3eb0985b570` |
| `cohort_features_v1` | `487507e63ea63cee0fa2accc2196f01e72f1e61cd2dbb75b24d8e4a45e44521d` |

The three benchmark id sidecars hold the internal identifiers of the benchmark slides, caches and extractions and never leave
the machine. The dual-path caches themselves live in the git-ignored processed directory.

## Hand-off to Phase 9

- Plan 09-03 reads `cohort_features_v1` (schema `cohort-features/1.0`, N/N, 150 of 150) for its pairing and needs nothing else from this phase.
- Plan 09-02 must delete or invert the API predict guard that refuses multi-encoder models today (and its test), when multi-encoder inference lands.
- V1 and V3 to V5 inherit the CC-BY-NC restriction (see "Licence").
- Every Phase 9 number is a new measurement; nothing in this report is an estimate of how the dual-path models will perform.
