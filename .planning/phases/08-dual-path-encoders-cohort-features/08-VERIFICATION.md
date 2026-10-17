---
phase: 08-dual-path-encoders-cohort-features
verified: 2026-10-18T00:00:00Z
status: human_needed
score: 4/4 roadmap success criteria verified; 5/5 requirement IDs satisfied at the claimed levels
behavior_unverified: 0
overrides_applied: 0
flagged_prohibitions: 5 # unverified-prohibition, human review recommended (judgment tier, non-authoritative verdicts below)
warnings:
  - id: CR-01
    summary: "Benchmark honesty_level() ignores slide and device; a future --multi run on an ad hoc slide or CPU with real weights would be labelled REAL-VERIFIED and could overwrite the committed CMU-1 JSON. Latent: no committed artefact is affected (verified)."
  - id: WR-05
    summary: "extract_features_multi publish loop is finalize-all-then-publish-one-by-one; 'all-or-nothing' holds for every tested failure path (encode, finalize) but not for a failure between two renames. Docstring/AGENTS.md/REQUIREMENTS wording overstates."
  - id: WR-07
    summary: "AnalysisPanel enables Run prediction for multi-encoder models that the API refuses until Phase 9. No such model is registered today, so latent UX defect."
  - id: WR-03
    summary: "Memory sampler fails open (0.0 instead of None on unreadable /proc), so D-43 PSS limit would pass on missing data. The committed benchmark carries real PSS values (1.9-2.0 GiB), so the committed decision is unaffected."
  - id: WR-02
    summary: "--verify-only without --split-file would write cv_split_sha256 null. The committed registry carries the real split digest (matches cv_split_v1.json.sha256)."
gaps: []
deferred: []
behavior_unverified_items: []
coincidental_reliance_items: []
human_verification:
  - test: "Confirm the four user-consent checkpoints actually happened as recorded (08-01 Q-C 'non-commercial use only', 08-05 package approval 'approved', 08-03 overnight cohort run approval, 08-16 benchmark approval)"
    expected: "You recall giving each approval before the corresponding action; the LICENSE_ACCEPTED.json accepted_at (2026-10-17T07:46:13Z) is after your Q-C reply"
    why_human: "A user's consent cannot be verified from the repository. SUMMARY.md quotes the replies and the orchestrator relays them, but neither is the user's own message (judgment-tier prohibitions 08-01#1, 08-03#2, 08-05#1, 08-16#1)."
  - test: "Decide whether CR-01 must be fixed before Phase 9 or Phase 16 re-run the --multi benchmark CLI (08-12 prohibition: synthetic must never be labelled REAL-VERIFIED)"
    expected: "Either accept the latent risk (committed JSONs are real and unmodified) or schedule the honesty_level(slide_is_real, device_is_cuda) fix"
    why_human: "Policy call: the prohibition is enforced for synthetic weights but not for ad hoc slide or CPU device (judgment-tier prohibition 08-12#2, partially held)."
---

# Phase 8: Dual-path encoders and cohort features - Verification Report

**Phase Goal:** The paper's two frozen branches, ConvNeXtV2-T (IN-22k) and Swin-T (IN-22k to 1k), are first-class encoders: installed explicitly with licence acceptance, loaded offline, with cached 768-d features for every cohort slide, produced by read-once multi-encoder extraction whose throughput and VRAM are measured.
**Verified:** 2026-10-18
**Status:** human_needed (all four success criteria are VERIFIED against the live codebase and data; the only open items are user-consent attestations that cannot be checked from the repo, plus advisory warnings)
**Re-verification:** No, initial verification
**Honesty target:** I+S; R on CMU-1, one TCGA slide and the full cohort. Met (see Truths).

## Goal Achievement

### Observable Truths (ROADMAP success criteria)

| # | Truth | Status | Evidence |
|---|-------|--------|----------|
| 1 | `weights status` shows both new encoders with licence and size; loading works with network disabled and returns 768-d; a tampered file is refused | VERIFIED | Ran `python -m wsi_ai.features.weights status --dest data/models/encoders`: ConvNeXtV2 `available true`, licence CC-BY-NC-4.0, `license_accepted true`, size 114561694/114561694, revision pinned, sha256 `6652fd90...`; Swin MIT, size 114286722, sha `ccf22229...`. `test_real_dual_encoders_output_768_offline` (real weights, `socket.connect` patched to raise) PASSED without skip, shape (2,768) finite. Independent tamper check: copied Swin weights to scratch, flipped one byte, `load_encoder` raised `EncoderUnavailableError: Encoder weights file failed checksum verification.` `test_tampered_weights_refused` PASSED. `test_golden_embeddings` PASSED against committed `src/ai/tests/data/encoder_golden.json` |
| 2 | One extraction job over CMU-1 writes three caches from a single patch read; resnet cache id identical to the pre-existing one; fp16-vs-fp32 cosine >= 0.999 | VERIFIED | Re-ran `test_real_worker_multi_encoder_extraction_end_to_end` live (real CUDA, real weights, 38.8 s): `cache_hits [F,F,F]`, dims [1024,768,768], `rows_loaded == 4524 == patch_count`, `shared_read True`, `feature_id == feat_4f087f39734f8c14` (the pre-Phase-8 pin recorded in ROADMAP/REQUIREMENTS/PROJECT since Phase 4). On-disk CMU-1: three caches, resnet created 2026-09-23 (untouched), ConvNeXtV2 and Swin created in the same second. `test_fp16_matches_fp32_on_real_cmu1_patches` PASSED on 256 real rows asserting min cosine >= 0.999 (committed benchmark: 0.999968 ConvNeXtV2, 0.999905 Swin, 0.999989 ResNet), so fp16 kept and no bf16 fallback needed |
| 3 | Cohort has ConvNeXtV2 and Swin caches for every slide; benchmark reports patches/s, read-wait share, peak VRAM, thermal drift for a 40x TCGA slide | VERIFIED | Independent disk check (own script, not the registry's claim): 150 slides in `cohort_features_v1.json` equal the 150 in `cohort_extractions_v1.json`; 450 caches opened with `open_feature_cache` (identity hash, row count == manifest patch_count, dim 1024/768/768, aligned patch_index), encoder id and extraction id match, weights sha matches the pins; 0 bad, sampled 1/7 for finiteness and zero rows: 0 problems. Registry `.sha256` equals file digest; `cv_split_sha256` matches `cv_split_v1.json.sha256`; `failures.json` is `[]`; `verify_report.json` n_ok 150 n_missing 0 n_misaligned 0. ResNet caches for all 150 are the 2026-10-15 originals. Committed `phase8_multi_encoder_tcga40x.json` (REAL-VERIFIED, role `tcga_40x_bench_a`, 40x JPEG, 12591 patches, RTX 3050): per-config patches/s, `read_wait_share`, `peak_gpu_memory_allocated_mib` 759.3 / reserved 1156, 30-min thermal `drift_pct 1.54` (60 samples). The benchmark slide is in the `dev` partition (sidecar cross-checked against the registry) |
| 4 | API process imports neither torch nor timm; AnalysisPanel requests exactly the encoders the selected model needs | VERIFIED | `test_api_process_does_not_import_torch` (subprocess, includes a multi-encoder `features/extract` POST; asserts torch, torchvision, timm, safetensors.torch absent from `sys.modules`) PASSED, as did `test_analysis_api.py` and `test_multi_encoder_api.py` (55 passed). Torch-free import guard parametrised over 9 modules PASSED. timm appears only in `timm_backbones.py` and the `[ml]` extra. `AnalysisPanel.tsx` derives `requiredEncoderIds` from `selectedModel.encoder_ids`, then `encoder_id`, and only then the legacy `encoders[0]` fallback; extraction posts `{extraction_id, encoder_id}` for one encoder and `{extraction_id, encoder_ids}` for several. vitest `AnalysisPanel` 18/18 PASSED including "requests every encoder the selected model needs" |

**Score:** 4/4 truths verified (0 present-but-behavior-unverified).

Behavior-dependent truths (state/ordering invariants): single-read ordering and per-encoder cache-hit skip, per-encoder OOM split, "failure publishes nothing" and "finalize failure aborts all writers" each have a named passing test in `test_multi_encoder_extraction.py` (full file passed, no skips). They are therefore VERIFIED on behaviour, not on symbol presence. The narrow residual (failure between two `publish()` renames) is WR-05 below.

### Requirements Coverage

All five IDs are declared across the 18 plans and each exists in REQUIREMENTS.md; no orphans (ENC-01..ENC-05 are the only Phase 8 IDs in the traceability table).

| Requirement | Source plans | Status | Evidence |
|-------------|--------------|--------|----------|
| ENC-01 (I,S,R) | 08-01, 08-04, 08-05, 08-17, 08-18 | SATISFIED | Two specs with pinned revision URLs, full sha256, licences; `--accept-license` gate (sha-bound acceptance record, `test_acceptance_record_bound_to_sha`, `test_nc_weights_unavailable_without_acceptance_record`); status shows licence and size; timm in `[ml]` only; offline load, 768-d asserted (SC1) |
| ENC-02 (I,S,R) | 08-02, 08-03, 08-06, 08-07, 08-08, 08-11, 08-13, 08-14, 08-16..18 | SATISFIED (caveat WR-05) | Raw uint8 dataset mode, one cache per encoder, per-encoder cache-hit skip, per-encoder OOM split, progress across encoders (tests pass); real CMU-1 job and cohort N/N (SC2, SC3). "All-or-nothing" holds for tested failure paths; see WR-05 |
| ENC-03 (I,S) | 08-02, 08-06, 08-08, 08-09, 08-10, 08-17, 08-18 | SATISFIED | `encoder_ids` accepted, legacy `encoder_id` still accepted (schema validator: either-or, unique, regex), composite job key dedup, AnalysisPanel derives encoders from the model (SC4). Multi-encoder prediction refused until Phase 9 by design (D-33) |
| ENC-04 (I,S,R) | 08-01, 08-04, 08-05, 08-08, 08-09, 08-16..18 | SATISFIED | No-network load, dims + golden checksum, wrong-sha refusal, fp16 parity on real patches, API import guard; all run and passed in this verification |
| ENC-05 (R) | 08-03, 08-11..18 | SATISFIED | CMU-1 and 40x TCGA benchmark JSONs (patches/s, read-wait, peak VRAM, 30-min thermal), N/N coverage independently re-verified, `failures.json` empty |

REQUIREMENTS.md levels (I,S,R / I,S / R) are not rounded up relative to the evidence I re-ran.

### Required Artifacts (spot-verified, not summary-derived)

| Artifact | Status | Details |
|----------|--------|---------|
| `src/ai/wsi_ai/features/encoder_specs.py`, `timm_backbones.py`, `weights.py`, `encoder.py` | VERIFIED | Substantive and wired: `load_encoder` calls `encoder_availability` (checksum then licence), then lazy-imports `build_timm_backbone` (sets `HF_HUB_OFFLINE=1` before `import timm`) |
| `src/ai/wsi_ai/features/extractor.py::extract_features_multi`, `patch_dataset.py` raw mode, `feature_store.py` | VERIFIED | Used by the worker; real job produced three caches |
| `src/ai/wsi_ai/workers/analysis_worker.py`, backend `analysis_service.py`, `schemas/analysis.py` | VERIFIED | Torch-free API, composite key, worker real test passes |
| `src/ai/wsi_ai/datasets/cohort_batch.py`, `experiments/prepare_features.py` | VERIFIED | Cohort registry written and independently re-validated |
| `src/ai/wsi_ai/features/multi_encoder_benchmark.py`, `experiments/benchmarks/benchmark_feature_extraction.py` | VERIFIED with CR-01 | Produced both committed REAL-VERIFIED JSONs |
| `experiments/benchmarks/phase8_multi_encoder_{cmu1,tcga40x}.json`, `src/ai/tests/data/encoder_golden.json` | VERIFIED | Committed, numbers and role labels only; privacy grep (slide/ext/feat/inf ids, TCGA barcodes, .svs, absolute paths) returns nothing across the report, both JSONs and golden |
| `docs/phase8-report.md`, ADR-39 (`docs/DECISIONS.md:1482`) | VERIFIED | Present; report states NOT CLAIMED for any classification or feature-quality claim; benchmark numbers match the JSONs |
| `src/frontend/.../AnalysisPanel.tsx`, `services/api.ts` | VERIFIED with WR-07 | Wired to `encoder_ids` |
| Git-ignored real artefacts (caches, licence record, registry, sidecars) | VERIFIED | Exist; none tracked in git (`git ls-files` finds no safetensors, LICENSE_ACCEPTED, h5, pth, cohort_features) |

### Key Link Verification

| From | To | Via | Status |
|------|----|-----|--------|
| `LICENSE_ACCEPTED.json` | `encoder_availability` | `weights_sha256` equal to installed digest | WIRED (record sha equals installed file; tamper and wrong-sha tests pass) |
| `AnalysisPanel` | `/features/extract` | `encoder_ids` built from `selectedModel` | WIRED (vitest asserts exact body) |
| worker job | `extract_features_multi` | `encoder_ids` spec to one shared read | WIRED (real run, `shared_read True`) |
| `prepare_features --verify-only` | `cohort_features_v1.json` | per-slide, per-encoder `open_feature_cache` | WIRED (matches my independent re-check) |
| benchmark CLI | `write_benchmark_artifacts` | sidecar sha refs in `inputs` | WIRED (sidecar sha256 equal the committed refs, checked) |

### Data-Flow Trace (Level 4)

Cached embeddings are real model output, not static: embeddings finite and non-zero on the sampled caches, precision parity against fp32 measured, golden embeddings reproduce from the weights, ResNet reproduced bit-identically (cos 1.0, id equal) through the new multi path. Status: FLOWING.

### Behavioral Spot-Checks and Probe Execution

| Behavior | Command | Result | Status |
|----------|---------|--------|--------|
| weights status | `python -m wsi_ai.features.weights status --dest data/models/encoders` | both encoders available, licence and size present | PASS |
| tamper refusal | scratch copy, 1 byte changed, `load_encoder` | `EncoderUnavailableError` checksum | PASS |
| SC1 + ENC-04 named tests (13) | pytest `-k` on real_dual_encoders_output_768_offline, tampered, golden, fp16 real, torch-free import | 13 passed, 0 skipped | PASS |
| SC2 real worker | pytest `test_real_worker_multi_encoder_extraction_end_to_end` | passed, 3 caches, 4524 rows, id equals pin | PASS |
| SC3 cohort | own script over 450 caches | 0 bad | PASS |
| SC4 backend | pytest `test_analysis_api.py test_multi_encoder_api.py` | 55 passed | PASS |
| SC4 frontend | `vitest run src/features/analysis` | 18 passed | PASS |
| Phase 8 ai suites (extraction, specs, guard, cohort_batch, benchmark, memory, timm) | pytest | all passed, no skips | PASS |

No probe scripts (`scripts/*/tests/probe-*.sh`) declared by Phase 8 plans; Step 7c not applicable. Full regression (backend, ai, experiments 475, vitest 28) was run by the orchestrator at 55897c1 and was not repeated.

### Anti-Patterns Found

Debt-marker scan (TBD/FIXME/XXX/TODO/HACK) over the 52 reviewed files: one `TBD` at `docs/DECISIONS.md:182`, pre-existing since 2026-09-20 (blame e4dc50d), not a Phase 8 change. No blockers. The code review's findings are assessed individually below.

### Code Review (08-REVIEW.md) judged against success criteria and must-haves

None of the 18 findings defeats a success criterion or leaves a must-have FAILED, because every claim in the committed evidence was re-derived independently above. They remain real defects and are reported as WARNINGs.

| ID | Verdict | Reasoning |
|----|---------|-----------|
| CR-01 critical | WARNING (latent integrity hole, not a BLOCKER) | Confirmed by reading: `honesty_level(encoders, weights_dir)` looks only at weights, `_prepare_multi` hard-codes `role=CMU1_ROLE`, default `--output` is the committed CMU-1 file. The two committed JSONs are demonstrably real (real slide metadata, host, role, sidecar sha match, git shows them unmodified, and my own live CMU-1 run agrees with the committed throughput). So no false claim exists today; but it weakens the 08-12 prohibition for ad hoc slide or CPU and is a data-loss path. Fix before the CLI is used again |
| WR-05 | WARNING | "All-or-nothing" documented in REQUIREMENTS/AGENTS/docstring is stronger than the code: finalize-all then publish sequentially. Tested failure paths publish nothing; a rename-time failure can leave one valid cache that a rerun reuses. Reword or add rollback |
| WR-07 | WARNING | Confirmed (`submit_prediction` raises for >= 2 encoders; button gated only on `encodersReady`). No multi-encoder model is registered before Phase 9, so not user-reachable today. Fix with Phase 9 |
| WR-03 | WARNING | Confirmed fail-open design plus a test asserting 0.0. Committed benchmark has real PSS values, so the recorded D-43 decision (4 workers) is based on real data |
| WR-02 | WARNING | Committed registry has the real, matching split digest; the null path is untested but not exercised |
| WR-01, WR-04, WR-06, WR-08, IN-01..IN-09 | WARNING/INFO | Quality and robustness items; none affects a committed result. WR-06 (nvidia-smi spawn inside the timed region) may bias the benchmark numbers slightly; they are labelled MEASURED with that sampler, not claimed as exact |

### Flagged Prohibitions (judgment tier; verdicts are NON-AUTHORITATIVE, human review recommended)

All 16 `must_haves.prohibitions` across the plans are `verification: judgment`. Evidence-checkable ones held; the five below are `unverified-prohibition` flags.

| Prohibition (plan) | Assessment |
|--------------------|------------|
| 08-01: no `--accept-license cc-by-nc-4.0` before the user's own message | FLAG: consent is human-attested; record timestamp 2026-10-17T07:46:13Z, `accepted_via "accept"`, SUMMARY quotes "non-commercial use only", orchestrator corroborates |
| 08-03: no overnight GPU run without approval | FLAG: human-attested |
| 08-05: no pip install before approval | FLAG: human-attested ("approved" quoted in SUMMARY) |
| 08-16: no GPU benchmark without approval | FLAG: human-attested |
| 08-12: synthetic never labelled REAL-VERIFIED | FLAG (partial): enforced for synthetic weights, not for ad hoc slide or CPU (CR-01) |
| 08-01 no weights/embeddings/licence record committed; 08-02 no ids/paths in report; 08-03 no sub-N/N close; 08-04 licence record only by CLI, sha-bound; 08-05 loader offline; 08-12 hygiene check not weakened; 08-13 no silent skip; 08-15 no test-partition benchmark; 08-16 no id sidecar committed; 08-17 no classification claim; 08-18 no rounding up | HELD on evidence (git ls-files, privacy grep, independent N/N check, partition cross-check, socket-patched test, REQUIREMENTS vs evidence) |

### Human Verification Required

1. **User-consent attestations.** Confirm you gave the Q-C ("non-commercial use only"), package ("approved"), overnight cohort run and benchmark approvals before the actions they gate. Expected: yes. Why human: consent cannot be verified from code; SUMMARY and orchestrator are not your own messages.
2. **CR-01 disposition.** Accept or schedule the fix (derive `REAL-VERIFIED` only for the pinned CMU-1 id or an auto-selected cohort slide on CUDA, and refuse the default committed output for unrecognised slides).

### Observations carried (honest, non-blocking)

- 08-03 system swap +8.4 MiB during the cohort run, cause unattributed; the D-43 swap criterion (<= 0) was evaluated on the benchmarks (swap delta 0 to -0.4 MiB), not the cohort run. Recorded in `docs/phase8-report.md`.
- `qc_final_v1.json` has no `.sha256` sidecar (not read by the extraction CLI; recorded).
- One slide per benchmark role, one pass per configuration; no run-to-run variance (stated limitation in the report).
- `.planning/ROADMAP.md` line 106 still shows Phase 8 unticked (`- [ ] **Phase 8`); the orchestrator should tick it at phase close (not touched here; the file has concurrent uncommitted Phase 10 edits).
- `docs/phase8-report.md` makes no encoder quality claim (checked), consistent with the honesty target.

### Gaps Summary

No gaps. The phase goal is achieved: both encoders are installed with licence gating and size reporting, load offline to 768-d, refuse tampered files, one real job over CMU-1 writes three caches from a single read with the pre-existing ResNet id preserved, the full cohort has all three caches (450 caches validated independently), the benchmark JSONs carry throughput, read-wait, peak VRAM and thermal drift for a 40x TCGA slide, and the API stays torch/timm-free with the panel requesting the model's encoders. Status is `human_needed` solely because judgment-tier prohibitions rest on user-consent facts the repo cannot prove and CR-01 needs an owner decision.

---

_Verified: 2026-10-18_
_Verifier: Claude (gsd-verifier)_
