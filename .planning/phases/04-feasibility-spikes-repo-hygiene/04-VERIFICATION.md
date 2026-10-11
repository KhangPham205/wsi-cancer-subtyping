---
phase: 04-feasibility-spikes-repo-hygiene
verified: 2026-10-11T00:00:00Z
status: human_needed
score: 9/10 must-haves verified
behavior_unverified: 0
overrides_applied: 0
re_verification: false
human_verification:
  - test: "Judge whether the recorded Ollama RSS in llm_runtime.json is a valid measurement, or schedule a re-measure"
    expected: "Peak Ollama RSS during the Qwen run should be on the order of the CPU-resident share of the model (about 3 GB: size 5378513303 minus size_vram 2242012773). The JSON instead records VmRSS peak 241 MB (ctx8192 stage 66.9 MB; anon 144 MB, file 97 MB)."
    why_human: "Verifying needs a model load, and this verification forbade loading models. spikelib.ollama_process_rss() sums /proc/*/comm entries that start with 'ollama'. The runner child may not match, or the weights may be mapped in a way the three fields miss. The SPK-01 requirement and ROADMAP SC2 name RSS explicitly. The number is labelled REAL-VERIFIED, and no ADR or report text relies on it. Options for the user: accept it as recorded, or fold an RSS-instrument check into the open-risk re-measure that ADR-29 already schedules before Phase 13 sets its LLMSpec pins."
deferred: []
---

# Phase 4: Feasibility Spikes and Repo Hygiene Verification Report

**Phase Goal:** Turn every hardware and toolchain unknown that could change the design into measured facts on this machine, and fix the two pre-existing defects that would corrupt later phases (git leakage of `data/`, and 20x slides being rejected by `target_mpp`).
**Verified:** 2026-10-11
**Status:** human_needed
**Re-verification:** No, initial verification
**Honesty target:** HYG is I+S (HYG-02 also R on CMU-1). SPK is R (measurements only, no product claims).

All code-level truths hold in the codebase. I re-ran the checks myself and did not rely on the SUMMARYs. One measurement-validity item (Ollama RSS) cannot be settled offline, so it goes to the user. There are no FAILED truths and no blockers.

## Goal Achievement

### Observable Truths (ROADMAP contract first, then plan-specific)

| # | Truth | Status | Evidence |
|---|-------|--------|----------|
| SC1a | `git ls-files data/` lists only README files | VERIFIED | `git ls-files data/` printed only `data/raw/README.txt`. The `.gitignore` block (lines 224-228) is `/data/*`, `!/data/raw/`, `/data/raw/*`, `!/data/raw/README.txt`. `git check-ignore --no-index -v` ignores `data/raw/CMU-1.svs`, `lib/python3.12/site.py` and `lib64/x` (root-anchored `/lib/` and `/lib64/`). It does not ignore `data/raw/README.txt` or `src/frontend/src/lib/util.ts`. `tests/test_repo_hygiene.py` (29 tests) passes with no skips. |
| SC1b | A slide with MPP 0.5023 extracts in `target_mpp=0.5` mode with its actual MPP recorded | VERIFIED (I+S) | I called `resolve_level0_footprint` directly. 0.5023 gives footprint 256, `mpp_tolerance_applied` True, `effective_mpp_x` 0.5023. 0.5263 is accepted and 0.5264 raises `MppOutOfToleranceError` whose message contains "finer". 0.53 raises, and `mpp_tolerance=0` raises (the strict check). Footprints match the plan's reference table: 0.499 gives 257, 0.2520 gives 508, 0.2325 gives 551, 0.2265 gives 565, and 0.5005, 0.504 and 0.525 give 256. The tolerance range `[0,0.10]` is enforced in `PatchExtractionConfig.__post_init__`, with 0.0 and 0.10 accepted and -0.01 and 0.1001 rejected. The API schema has `Field(ge=0.0, le=0.10)`. `test_patch_api.py` (tolerance at the API, manifest `resolution` block) passes. |
| SC1c | CMU-1's existing extraction ID is unchanged | VERIFIED (R on CMU-1) | I ran `test_cmu1_extraction_id_and_fingerprint_unchanged`. It passed, not skipped, into a tmp `processed_dir`. It asserts `ext_8517d0cebf0b6e74` and fingerprint `a66ef456...b33da`. The real artifact `data/processed/slide_f1b85e66658ec8c9/ext_8517d0cebf0b6e74` was created by Phase 3 before this change, and its md5s were identical before and after my run. `cache_key()` and `_config_to_dict` add `\|mpt=` and `mpp_tolerance` only when `mpp_tolerance_applied` is true. Golden IDs `ext_8517d0cebf0b6e74`, `ext_71127863600863c3` and `ext_71d11269347b7894` are pinned in `src/ai/tests/test_patch_extraction.py`. |
| SC1d | `max_patch_count` and `max_grid_patches` raise an explicit error instead of truncating (HYG-02) | VERIFIED | `PatchCountLimitError` is raised in `patch_sampling._grid_positions` and `generate_patch_grid`. The backend maps it to `PatchCountLimitExceededError` (422, `patch_count_limit_exceeded`), caught before the generic `ValueError` branch. |
| SC1e | The extract response carries no absolute path (HYG-03, D-14/D-15) | VERIFIED | `output_dir` is gone from `PatchExtractionResponse` in `patches.py`, and `data_dir` is gone from `HealthResponse`, the `/health` route and `api.ts`. A grep of `src/backend/app/{api,schemas}` and `api.ts` finds no `output_dir`, `data_dir` or `processed_dir` outside one comment. The frontend `tsc --noEmit` is clean. |
| SC2a | `llm_runtime.json` reports TTFT, decode and prefill tok/s, VRAM split, enum-constrained JSON validity, determinism and unload recovery. An ADR records a go or fallback decision. | VERIFIED | `spike-result/1.0` envelope, `honesty_level` REAL-VERIFIED, digest match against the pin `845dbda0...`. ctx 8192 warm: decode 10.515 tok/s, prefill 691.087 tok/s, TTFT 2.865 s. ctx 4096 warm: decode 10.758, prefill 705.321, TTFT 2.807. Placement: `size_vram` 2242012773 of `size` 5378513303, 11 of 29 layers, gpu_fraction 0.4168. `structured` has `json_valid_rate` 1.0 and `enum_valid_rate` 1.0 for k=3/5/8. Determinism is recorded as `deterministic: false` (eval_counts 112/100/100), which is a measured negative and is honestly reported. Unload recovery: `ps_empty_s` 0.177 and `vram_recovered_s` 0.195. The verdict is `fallback` (decode passed, swap_out 513995 pages against the limit 2560), which is consistent with R-15 as written. ADR-29 (DECISIONS.md:465) records it as "Accepted (user, 2026-10-11), amended", with D2 kept and the swap risk left open, the unmeasured q4_K_S kept as an alternative, and the JSON verdict left unedited. All 44 evidence pointers in DECISIONS.md resolve via `spikelib.resolve_evidence_pointer`. |
| SC2b | `llm_runtime.json` reports a valid measured Ollama RSS | UNCERTAIN (WARNING) | The fields exist (`results.memory.ollama_rss_{vm,anon,file}_bytes`), but the values look too low for the model. See Human Verification item 1. |
| SC3 | The embedder, qdrant `:memory:`, timm encoder, GDC download and WeasyPrint-VI numbers are in `experiments/benchmarks/*.json`. Every E-marked estimate has a measurement or is explicitly deferred. | VERIFIED | `embedder_runtime.json`: warm p50 205.6 ms and p95 221.9 ms, cold 1783.9 ms, batch 16 in 14782 ms, `num_gpu0_honoured` true (`bge_size_vram` 0), Qwen not evicted, cosine batched-vs-single min 0.9999999999999989, cosine CPU-vs-GPU min 0.99999 (above the 0.999 bar), dim 1024, overflow HTTP 400, digest recorded. `qdrant_memory.json`: 2000 x 1024 hydrate 0.264 s, unfiltered p50/p95 4.90/7.55 ms, MatchAny-filtered about 27 ms, `exact_top1_agreement` 1.0, `torch_in_sys_modules_after_import` false (a 5000-point run is also present). `timm_encoders.json`: both encoders `offline_load_ok` true with output `[2,768]`, `head_equivalence_max_abs_diff` 0.0, real extractor path 283.25 and 357.75 patches/s, fp16-vs-fp32 meets 0.999, bf16-vs-fp32 fails for both (recorded). `gdc_download.json`: roles `A_j2k` (OpenSlide compression J2K) and `B_jpeg40x`, each with 206 resume, `resume_offset_ok`, `md5_ok`, `content_md5_matches`, `open_ok` and 40x decode rates. Throughput is 0.512 and 1.402 MB/s, decision `direct_api`. `weasyprint_vi.json`: `only_embedded_noto_subsets` true, `vi_roundtrip_ok` true, `torch_imported_in_child` false, URL fetcher with `allowed_protocols=['data']`, `refused_count` 2, render 265 ms (1 page) and 239 ms (5 pages), decision go. `estimates_ledger.json` has 19 entries. Every research SUMMARY **E** row (patches per slide, cohort extraction time, Qwen decode and report/follow-up latency, expected AUC, detectable delta, corpus v1) has an entry, either measured with a pointer, derived, analytic, or `deferred_to` Phase 7, 8, 11, 16 or 17. All 24 ledger pointers resolve. |
| SC4 | Existing suites stay green with new tests added | VERIFIED | I ran: `src/ai` 234 passed (baseline 207); `experiments` 212 passed (baseline 4); `src/frontend` vitest 16 passed (baseline 16) and `tsc --noEmit` clean; backend 127 tests collected (baseline 88), with the subset I ran (`test_api_slides`, `test_analysis_api`, `test_repo_hygiene`, `test_patch_api`, and the CMU-1 gate) all passing with no skips and no experiments skips. The orchestrator separately recorded the full backend 127 passed and Playwright 1 passed. I did not run the full backend or Playwright myself, to avoid touching `data/processed`. |
| P1 | D-41: the API process imports none of torch, timm, qdrant_client, weasyprint | VERIFIED | `tests/test_analysis_api.py` (includes `does_not_import_torch`) passes. The spikes live under `experiments/spikes`, outside the backend. |
| P2 | ADR-28 (no pull) is enforced | VERIFIED | `ollamalib.ALLOWED_PATHS` is an allowlist. There is no pull method, and a grep finds no `/api/pull` request in any other spike. `GET /api/ps` is `{"models":[]}` now (no model resident). |
| P3 | Committed benchmark JSON, docs and report contain no TCGA barcode, GDC UUID, slide file name, absolute path or user name | VERIFIED | A grep for TCGA barcodes, UUIDs, `/home/`, `/media/` and the user name over `experiments/benchmarks`, `docs/phase4-report.md`, `DECISIONS.md`, `DEV_GUIDE.md`, `TODO.md`, `AGENTS.md` and `spikes/README.md` found nothing. `test_benchmark_json_hygiene.py` passes. The downloaded TCGA slides sit under `data/raw/tcga_nsclc/`, which is ignored (`.gitignore:227`). |
| P4 | A debt-marker scan of phase-modified source and docs finds nothing | VERIFIED | `TBD`, `FIXME` and `XXX` are absent from `experiments/spikes`, the new spike tests, `src/ai/wsi_ai/imaging`, `src/backend/app` and `docs/phase4-report.md`. |

**Score:** 9/10 truths verified (SC2b UNCERTAIN, routed to a human). `behavior_unverified`: 0.

The one `verification: backstop` truth (04-01, HYG-03 concurrency, "persist_extraction keeps its atomic publish") is covered structurally. The git diff shows `persist_extraction` and `atomic_publish_dir` untouched, and `test_rewrite_replaces_atomically` passes. Interrupted or concurrent behaviour is neither newly tested nor changed.

### Plan-text defects: judgment

| Recorded defect | Verdict | Reasoning |
|-----------------|---------|-----------|
| (a) 04-03 Task 10 jq expected `.results.points`, `.results.query.unfiltered` and flat `.results.query.filtered.p95_ms`. The JSON writes `n_points`, `unfiltered` and `filtered.{field}.{p50,p95}`. | Plan-text defect, not a gap | I read `qdrant_memory.json`. The must_have data (import_s, hydrate parts, 2000 x 1024, unfiltered and MatchAny-filtered p50/p95, exact top-1, rss_delta, torch check) is all present. |
| (b) 04-04 Task 4 jq `.results.slide_role` against actual `.results.slide.slide_role`. | Plan-text defect | `timm_encoders.json` has `results.slide.slide_role = "cmu1"`. |
| (c) 04-04 Task 1 regex `^[A-Z]{6}\+NotoSans` against real `Noto-Sans` names. | Plan-text defect, implementation correct | `spike_weasyprint_vi._SUBSET_NAME = ^[A-Z]{6}\+Noto-?Sans`. It requires `emb=yes` and `sub=yes` on every row, and an empty table gives False. The JSON records font names `Noto-Sans`, `Noto-Sans-Bold` and `Noto-Sans-Mono`. |
| User-directed: the orchestrator ran `fetch --accept-license cc-by-nc-4.0` on the user's instruction. | Recorded user decision, not a gap | Documented in the 04-04 SUMMARY, ADR-31, the README and the report. The licence (CC-BY-NC-4.0) is recorded in `timm_encoders.json`. The weights are under the ignored `data/`. |
| `llm_runtime.json` `conditions.*_before` hold post-run values. | Accepted by the user ("Annotate, keep JSON") | ADR-29 "Data caveat" documents it. The true pre-run values are in `results/preflight/baseline`. Code was fixed in 6120104. |
| HYG-02 R on a real 20x slide was not done (no role C). | Not a gap against the honesty target | The target is "I+S, also R on CMU-1". The tolerance path is covered by I/S tests, and CMU-1 R is verified (SC1c). The 04-04 SUMMARY states this limit openly. |

### Required Artifacts

| Artifact | Status | Details |
|----------|--------|---------|
| `.gitignore` data block | VERIFIED | Order is correct, root-anchored lib rules. |
| `src/ai/wsi_ai/imaging/patch_extraction.py` (`resolve_level0_footprint`, `MppOutOfToleranceError`, `PatchCountLimitError`, `mpp_tolerance`) | VERIFIED | Substantive and wired. `patch_sampling` and `patch_service` call it, and `patch_manifest` writes the `resolution` block. |
| `patch_manifest.py` (conditional identity, `resolution` block, `compute_extraction_id(mpp_tolerance_applied=)`) | VERIFIED | Used by the backend and by `experiments/prepare_features.py` (D-13, with `test_prepare_manifest_tolerance.py`). |
| `src/backend/app/errors.py` `PatchCountLimitExceededError` | VERIFIED | Raised in `patch_service` and mapped to 422. |
| `experiments/spikes/spikelib.py`, `ollamalib.py`, `spike_*.py` (6 spikes), `build_estimates_ledger.py` | VERIFIED | Substantive (299 to 1305 lines each) and covered by `test_spike*`, `test_estimates_ledger` and the JSON hygiene test. |
| `experiments/benchmarks/{llm_runtime,embedder_runtime,qdrant_memory,timm_encoders,gdc_download,weasyprint_vi,estimates_ledger}.json` | VERIFIED | Real measured values, REAL-VERIFIED envelopes. See SC2b for the one questionable field. |
| `docs/DECISIONS.md` ADR-26..31 in the "Phase 4" section before "Not yet decided" | VERIFIED | ADR-26 and 27 Accepted; ADR-28, 30 and 31 Accepted; ADR-29 Accepted, amended. |
| `docs/phase4-report.md` | VERIFIED | 224 lines, Vietnamese. |

### Key Link Verification

| From | To | Status | Details |
|------|----|--------|---------|
| `generate_patch_grid` | `resolve_level0_footprint` | WIRED | Replaces `compute_level0_footprint`, which remains a tuple-returning wrapper. |
| `patch_service.preview` | `compute_extraction_id(..., mpp_tolerance_applied=result.mpp_tolerance_applied)` | WIRED | Identity is conditional on the tolerance. |
| `PatchGridResult` | API response (`effective_mpp_*`, `mpp_tolerance_applied`) | WIRED | Also in the extract response, the manifest `resolution` block, `PatchExtractionSummary.resolution` and `api.ts`. |
| `PatchCountLimitError` | HTTP 422 `patch_count_limit_exceeded` | WIRED | Caught before the generic `ValueError` branch. |
| ADR evidence pointers and ledger pointers | benchmark JSON | WIRED | 44 and 24 pointers all resolve. |
| `experiments/prepare_features.py` | `compute_extraction_id` | WIRED | Same ID as the backend, with and without the tolerance. |

### Data-Flow Trace (Level 4)

Not applicable to rendered UI data. The benchmark JSON values are written by the spike scripts from real server responses and `/proc` and `nvidia-smi` readings. The ledger's measured entries are pointer reads of those JSONs. Derived and analytic entries carry formulas. Only the RSS field (SC2b) is doubtful.

### Behavioral Spot-Checks

| Behavior | Command | Result | Status |
|----------|---------|--------|--------|
| Tolerance matrix and footprints | In-process call of `resolve_level0_footprint`, 11 MPP values plus strict mode and range edges | Matches the plan table exactly | PASS |
| CMU-1 identity gate | `pytest tests/test_phase2_real_svs.py -k cmu1_extraction_id_and_fingerprint_unchanged` | 1 passed, not skipped, real artifact md5 unchanged | PASS |
| Suites | `src/ai` 234 passed; `experiments` 212 passed; vitest 16 passed; `tsc` clean; backend subset passed | | PASS |
| Evidence pointers | `spikelib.resolve_evidence_pointer` over 24 ledger pointers and 44 ADR pointers | 0 bad | PASS |
| No resident model | `curl /api/ps` | `{"models":[]}` | PASS |

I did not run any spike, network request, install or model load. I did not run Playwright or the full backend suite.

### Probe Execution

SKIPPED. No `probe-*.sh` is declared or present for this phase.

### Requirements Coverage

Plan frontmatter IDs: 04-01 [HYG-01, HYG-03], 04-02 [HYG-02], 04-03 [SPK-01, SPK-02], 04-04 [SPK-03, SPK-04, SPK-05]. This is 8 of 8 IDs, with no orphaned requirement and no duplicate claim.

| Requirement | Source Plan | Status | Evidence |
|-------------|-------------|--------|----------|
| HYG-01 (I,S) | 04-01 | SATISFIED | SC1a. |
| HYG-02 (I,S,R on CMU-1) | 04-02 | SATISFIED | SC1b to SC1d. The R part is the CMU-1 identity gate. There is no real 20x slide (stated openly). |
| HYG-03 (I,S) | 04-01 | SATISFIED | SC1e. |
| SPK-01 (R) | 04-03 | SATISFIED, with one warning | SC2a. SC2b covers the RSS field. |
| SPK-02 (R) | 04-03 | SATISFIED | SC3 (embedder and qdrant). |
| SPK-03 (R) | 04-04 | SATISFIED | SC3 (timm). |
| SPK-04 (R) | 04-04 | SATISFIED | SC3 (GDC). Two roles, one of them J2K. |
| SPK-05 (R) | 04-04 | SATISFIED | SC3 (WeasyPrint). |

Bookkeeping: the `REQUIREMENTS.md` traceability table (lines 539-540) still says "Pending" for these 8 IDs, while their checkboxes are `[x]`. The orchestrator should flip the table when it marks the phase complete.

### Anti-Patterns Found

None. There are no debt markers and no stub patterns in the files this phase modified. The only items worth noting are informational and already documented: the post-run `conditions.*_before` values in `llm_runtime.json`, and the system-wide swap counter, which ADR-29 states cannot be attributed to Ollama.

### Human Verification Required

#### 1. Ollama RSS plausibility in `llm_runtime.json`

**Test:** Compare `results.memory.ollama_rss_*` in `experiments/benchmarks/llm_runtime.json` with what the runner process actually uses during a Qwen2.5-7B q4_K_M run at `num_ctx` 8192. For example, run `ps -o rss` or `/proc/<pid>/status` on every process in the Ollama process tree while a model is loaded, or read `smem`.
**Expected:** Roughly 3 GB for the CPU-resident share of the model (`size` 5378513303 minus `size_vram` 2242012773), plus KV cache and overhead. The JSON records a peak `VmRSS` of 241 MB for the whole run and 66.9 MB for the ctx 8192 stage, with `RssFile` 97 MB.
**Why human:** Checking needs a model load, which this verification excluded. `spikelib.ollama_process_rss()` sums only `/proc/*/comm` values that start with "ollama", so it may miss the runner. The figure is labelled REAL-VERIFIED, and ROADMAP SC2 and SPK-01 both name RSS. No ADR or report text relies on the number, and the go/fallback verdict does not use it (it uses decode tok/s and swap-out pages). The user can accept it as recorded, or add an RSS-instrument check to the re-measure that ADR-29 already schedules before Phase 13 sets its LLMSpec pins. If the value is wrong, it should be annotated, because the JSON must not be edited by hand.

### Gaps Summary

No gaps. Every ROADMAP success criterion and every requirement ID is satisfied in the codebase, and the recorded plan-text defects do not affect the must-haves. Status is `human_needed` only because of the RSS plausibility item, which is a warning about one number in a measurement file, not a failed truth. If the user accepts the RSS value or schedules the re-check, the phase can be treated as passed.

---

_Verified: 2026-10-11_
_Verifier: Claude (gsd-verifier)_
