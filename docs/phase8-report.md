# Phase 8 Report: dual-path encoders and cohort features

> Language: English (D-44). Code, API and technical documentation: English.
> Status: skeleton created by plan 08-02; the later sections are filled by plans 08-03 and 08-17.
> Committed text carries counts, role labels and measured numbers only. It never carries slide, extraction,
> feature, inference or job ids, slide file names, TCGA barcodes or data paths (R-43).

## Honesty legend

| Label | Meaning |
|-------|---------|
| MEASURED | A number copied from a run that really executed (a JSON result, a printed test runtime, a committed benchmark). Not recomputed, not rounded up. |
| REAL-VERIFIED | A behaviour shown on real data (real slide, real weights, real GPU) by a test or an app run that passed without a skip. |
| E | An estimate or a projection that no run has confirmed. Always named as such, and replaced by a measurement when one exists. |

Role labels used instead of identifiers: `cmu1` is the single real CMU-1 development slide (4524 patches in its
pinned extraction).

## Benchmarks

_Filled by plans 08-16 and 08-17._

## Cohort parameters

_Filled by plan 08-03._

## Cohort extraction run

_Filled by plan 08-03._

## Failures during the run and their resolution

_Filled by plan 08-03._

## Precision decision

_Filled by plan 08-17. The per-encoder decision made in 08-01 (fp16 autocast for both new encoders, minimum cosine
against fp32 of 0.99997 and 0.99996 on 256 real cmu1 rows) is the input to that section._

## Storage

_Filled by plan 08-03._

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
