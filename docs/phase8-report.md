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
