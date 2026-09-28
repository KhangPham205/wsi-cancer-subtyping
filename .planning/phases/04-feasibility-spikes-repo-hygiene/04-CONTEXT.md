# Phase 4: Feasibility spikes & repo hygiene - Context
**Gathered:** 2026-09-28
**Status:** Ready for planning
**Milestone:** v1.0 ClinicGraphRAG-WSI · **Requirements:** HYG-01, HYG-02, HYG-03, SPK-01, SPK-02, SPK-03, SPK-04, SPK-05 · **Honesty target:** HYG-01 I+S · HYG-02 I+S+R (R = CMU-1 extraction ID and manifest fingerprint unchanged, checked on the real slide; the tolerance path itself is R only if the optional 20× TCGA slide C is downloaded) · HYG-03 I+S · SPK-01..05 R (measurements on this machine only, no product claims) · **Depends on:** nothing (first v1.0 phase). It consumes the shipped v0.3 code (Phases 1–3) and the CMU-1 artifacts under `data/`.

<domain>
## Phase Boundary

**This phase delivers:**
1. **HYG-01.** The `data/` git boundary:
   - `.gitignore` ignores everything under `data/` except `data/raw/README.txt`;
   - the PyPA `lib/`/`lib64/` rules are anchored to the repo root;
   - a test proves `git ls-files data/` lists only README files, that every future `data/*` artifact path is ignored, and that no planned source path is ignored.
2. **HYG-02.** `target_mpp` extraction accepts slides within a relative MPP tolerance (default 0.05):
   - it records the slide and effective MPP;
   - the tolerance enters `cache_key()` and the manifest only when it changed the geometry;
   - both patch-count limits raise an explicit error instead of truncating;
   - golden tests pin the existing IDs.
3. **HYG-03.** No filesystem path in any JSON response: `output_dir` is removed from `POST /patches/extract`, and `data_dir` is removed from `GET /api/health` (same rule, found while reading `routes/slides.py:25`).
4. **SPK-01..05.** Measured facts for the LLM, embedder, qdrant `:memory:`, timm encoders, GDC download and WeasyPrint-VI:
   - one JSON each under `experiments/benchmarks/`, with a common envelope, committed with no paths or barcodes;
   - an estimates ledger that maps every SUMMARY "E" number to a measurement or to its owner phase;
   - ADR-26..ADR-30.

**Explicitly NOT in this phase (owner):**
- The `GpuLease` and the production Ollama-unload helper belong to Phase 5 (RUN-01). The spikes use a spike-local unload and preflight checks only.
- `prepare_features.py --mpp-tolerance`, `--partition` and `--pilot`, batch manifests and the 10-slide pilot belong to Phase 7 (07-CONTEXT D-05, BAS-01). Phase 4 only makes the extraction-ID computation tolerance-aware there.
- These belong to Phase 8 (ENC-01..05):
  - `EncoderSpec` registration of ConvNeXtV2/Swin, timm builders and `preprocess_uint8_batch`;
  - the weights CLI `--accept-license`/`accept`, `LICENSE_ACCEPTED.json` and `extract_features_multi`;
  - the `[ml]` timm pin in `src/ai/pyproject.toml`.
- The GDC client, selection builder, header probe, downloader and QC belong to Phase 6 (DATA-01..05).
- `OllamaProvider`, `LLMSpec`, prompts and the rule engine belong to Phase 13. Job lanes, `/api/assistant/status` and the full import-guard extension (SVC-06) belong to Phase 14. ADR-25 is reserved for Phase 14 (14-CONTEXT D-39).
- These belong to Phases 11–12:
  - `OllamaEmbedder`/`FakeHashEmbedder`, the index store and `QdrantMemoryStore`;
  - the `[rag]`/`[rag-build]` extras.
- The WeasyPrint renderer, vendored fonts, the locked fetcher and the `[report]` extra belong to Phase 15 (D-49/D-50).
- The manifest-backed patch thumbnail (`patch_service.py:237-255` in-memory `_find_patch`, CODEBASE F9) belongs to Phase 10 (XAI-02).
- Evaluation-grade latency (P1–P9) and the final "Estimates → measurements" report belong to Phase 17 (EVR-05).
- `httpx` as a core `wsi-ai` dependency belongs to Phase 6/13. `.env.example` is deny-listed for agents, and Phase 4 adds no `WSI_` setting.
- **No identity changes:** `PreprocessingConfig`/`FeatureCacheIdentity` fields, `FEATURE_ALGORITHM_VERSION`, `INFERENCE_PIPELINE_VERSION`, patch `ALGORITHM_VERSION` ("1.0.0") and `MANIFEST_FORMAT_VERSION` ("1.1") all stay unchanged.
</domain>

<decisions>
## Implementation Decisions

### A. Repository data boundary (HYG-01; R-04, CODEBASE F12)
- **D-01** `.gitignore` lines 224–231 (the comment through `data/jobs/`) are replaced by the block below. Lines 232–234 (`experiments/runs/`, `*.tiles/`, `.dzi_cache/`) and 253–255 (`perf_results/`, `*.perf.json`) are kept.
  ```
  # data/ is local-only: slides, derived artifacts, weights, indexes, DBs, reviews, staging.
  /data/*
  !/data/raw/
  /data/raw/*
  !/data/raw/README.txt
  ```
  The directory has to be re-included (`!/data/raw/`) because git never descends into an ignored directory, so R-04's literal `data/*` + `!data/raw/README.txt` would not re-include the file. The README is tracked today (`git ls-files data/` → `data/raw/README.txt`).
- **D-02** `.gitignore:17` `lib/` → `/lib/` and `:18` `lib64/` → `/lib64/`. No other PyPA rule is changed. The forward-path test (D-03) catches any future collision with `build/`, `dist/`, `env/`, `downloads/`, `*.manifest` or `*.spec`.
- **D-03** New `src/backend/tests/test_repo_hygiene.py`. It uses `git -C <repo> check-ignore -q <path>` (exit 0 = ignored, 1 = not ignored), with the repo root at `Path(__file__).resolve().parents[3]`. The module is skipped if git is missing or the tree is not a work tree.
  - **Ignored (must be):**
    - `data/raw/CMU-1.svs`, `data/raw/tcga_nsclc/slides/f/x.svs`, `…/x.svs.part`
    - `data/processed/slide_x/ext_y/patches.h5`, `data/models/encoders/e/model.safetensors`, `data/jobs/gpu.lock`
    - `data/knowledge/raw/s/v/a.html`, `data/indexes/rag/active.json`
    - `data/assistant/assistant.sqlite3`, `data/audit/a.sqlite3`
    - `data/staging/tcga_nsclc/quarantine/x`, `data/reviews/x.csv`, `data/cache/x`, `data/splits/x.json`, `data/spikes/x.pdf`
    - root `lib/python3.12/site.py`, `lib64/x`
  - **Not ignored (must be):**
    - `data/raw/README.txt`
    - `src/frontend/src/lib/util.ts`, `src/ai/wsi_ai/lib/helpers.py`, `src/backend/app/lib/x.py`
    - `knowledge/sources.yaml`, `knowledge/kg/nsclc_luad_lusc.kg.yaml`
    - `experiments/spikes/spike_llm_runtime.py`, `experiments/benchmarks/llm_runtime.json`, `experiments/configs/eval_protocol.yaml`
    - `src/ai/wsi_ai/reporting/fonts/NotoSans-Regular.ttf`, `src/ai/wsi_ai/generation/texts/safety_texts_v1.yaml`
- **D-04 Benchmark JSON policy.** Committed JSON under `experiments/benchmarks/` holds measurements only. It must not contain:
  - absolute paths: a string matching `^/(?!api/)`, `^[A-Za-z]:[\\/]`, or containing `/home/`, `/media/`, `/Users/` or `file://`;
  - TCGA barcodes (`TCGA-[0-9A-Z]{2}-[0-9A-Z]{4}`) or slide file names;
  - the host name or user name.

  GDC file UUIDs and opaque `slide_`/`ext_` IDs are allowed. This is enforced for **every** `experiments/benchmarks/*.json` by `experiments/tests/test_benchmark_json_hygiene.py`, which also covers later phases' files (07 `tcga_resnet_pilot.json`, 08 `phase8_*.json`, 13, 15, 17).

### B. MPP tolerance and explicit limits (HYG-02; DATASET §4.2, ADR-15)
- **D-05** New constants in `src/ai/wsi_ai/imaging/patch_extraction.py`: `DEFAULT_MPP_TOLERANCE = 0.05` and `MAX_MPP_TOLERANCE = 0.10`.
  - A new field `mpp_tolerance: float = DEFAULT_MPP_TOLERANCE` is **appended after** `allow_upsampling`, so that positional construction still works. Phase 6 D-40 uses `PatchExtractionConfig(256, 256, TARGET_MPP, 0.5, 0.5, min_tissue_fraction=0.1, mpp_tolerance=0.05)`.
  - `__post_init__` raises `ValueError` unless `0.0 ≤ mpp_tolerance ≤ 0.10`.
- **D-06 Algorithm (target_mpp only; native_level ignores the tolerance).**
  - For each axis: `fp = out × target / slide_mpp`, `eff = fp / out`.
  - If `allow_upsampling is False` and `(1 − tol) ≤ eff < 1 − 1e-9`, set `fp := out` (a level-0 read of exactly the output size, with no resize), set `eff := 1.0`, and mark the axis as clamped.
  - Then `eff_ds = min(eff_x, eff_y)` → the unchanged `select_native_level`.
  - With `allow_upsampling=True` the behaviour is exactly the legacy one; the tolerance is the alternative to upsampling.
  - Reference cases, computed with the current code:
    - 0.499 (CMU-1) → 257 px, not clamped;
    - 0.2520 → 508, 0.2325 → 551, 0.2265 → 565, all not clamped;
    - 0.5005 / 0.5023 / 0.504 / 0.525 → clamped to 256 (today these raise "finer than the finest native level");
    - 0.53 → still raises, because eff 0.9434 < 0.95.
  - Boundary: 0.5263 is accepted (eff ≈ 0.9500); 0.5264 is rejected.
- **D-07 Resolution result.**
  ```python
  @dataclass(frozen=True)
  class FootprintResolution:
      footprint_w: int; footprint_h: int; native_level: int; native_downsample: float
      mpp_tolerance_applied: bool = False
      slide_mpp_x: float | None = None; slide_mpp_y: float | None = None
      effective_mpp_x: float | None = None; effective_mpp_y: float | None = None
      def as_tuple(self) -> tuple[int, int, int, float]: ...
  def resolve_level0_footprint(config, slide_mpp_x, slide_mpp_y, level_downsamples) -> FootprintResolution
  ```
  - `effective_mpp_axis = slide_mpp_axis × footprint_axis / output_axis`, or None without MPP.
  - `compute_level0_footprint(...)` keeps its 4-tuple signature as `resolve_level0_footprint(...).as_tuple()`, so the existing tests and callers are untouched.
- **D-08 Identity rule (existing IDs unchanged when not applied).**
  - `PatchExtractionConfig.cache_key(self, *, mpp_tolerance_applied: bool = False)`: the base string is byte-identical to today's. When applied, it appends `|mpt={self.mpp_tolerance}`.
  - `compute_extraction_id(slide_id, config, roi, tissue_mask_id, *, mpp_tolerance_applied: bool = False)` (`patch_manifest.py:63-71`).
  - `_config_to_dict(config, *, mpp_tolerance_applied=False)` (`:160-173`) adds `"mpp_tolerance"` **only when applied**. This dict feeds `geometry_config()` → the manifest fingerprint (`:224-252`) → `feature_id`. `read_config()` reads `cfg.get("mpp_tolerance", DEFAULT_MPP_TOLERANCE)`.
  - **Goldens (computed read-only on the current code):**
    - CMU-1: `slide_f1b85e66658ec8c9` + native L0/256/mtf 0.1/`mc=5000` + `mask_bca7cc324f46078c` → `ext_8517d0cebf0b6e74`. Its cache key is `patch_extraction_v1:1.0.0|ow=256|oh=256|rm=native_level|tmx=None|tmy=None|nl=0|sx=None|sy=None|mtf=0.1|bp=skip|mc=5000`.
    - Synthetic: `slide_5ba9d48a1b38abdf` + native L0 defaults + no mask → `ext_71127863600863c3`.
    - Target mode, not applied: CMU-1 slide + target 0.5/0.5, mtf 0.1, `mc=100000` + `mask_bca7…` → `ext_71d11269347b7894`.
    - Applied key: `…|mc=100000|mpt=0.05`.
- **D-09** `PatchGridResult` (`patch_sampling.py:46-64`) gains fields with defaults, appended after `roi`: `mpp_tolerance: float | None = None`, `mpp_tolerance_applied: bool = False`, `slide_mpp_x/y: float | None = None`, `effective_mpp_x/y: float | None = None`.
  - `generate_patch_grid` calls `resolve_level0_footprint` (`:103-105`).
  - `PatchRecord.actual_mpp_x/y` keeps today's meaning, the slide level-0 MPP (`:149-150`), which is documented. The output-pixel MPP is `effective_mpp_*`.
- **D-10 Manifest `resolution` block.** `write_patch_manifest` adds this top-level key:
  `"resolution": {resolution_mode, slide_mpp_x, slide_mpp_y, target_mpp_x, target_mpp_y, effective_mpp_x, effective_mpp_y, relative_mpp_error_x, relative_mpp_error_y, mpp_tolerance, mpp_tolerance_applied}`
  - `relative_error = (effective − target) / target`, signed, 6 dp. The target and tolerance fields are null in native mode.
  - The key is not in `_REQUIRED_KEYS` (`:295-298`) or `geometry_config()`, so fingerprints are unchanged. Old manifests without it still load.
  - `manifest_summary` (`:370-383`) adds `"resolution"`, and backend `PatchExtractionSummary` (`schemas/analysis.py:34-44`) gains `resolution: dict[str, Any] | None = None`.
- **D-11 Explicit limits.** A new `PatchCountLimitError(ValueError)` in `patch_extraction.py` with attributes `limit_name: Literal["max_grid_patches", "max_patch_count"]`, `limit: int`, `required: int | None`.
  - (a) `_grid_positions` (`patch_sampling.py:191-226`) raises once candidates would exceed `PatchGridConfig.max_grid_patches` (default 200 000), instead of silently returning at `:221-222`. Exactly `max` candidates is allowed.
  - (b) `generate_patch_grid` raises when **accepted** patches exceed `config.max_patch_count` (default 100 000; the docstring at `:81-82` is corrected to "accepted patches").
  - Research correction: the silent cap is `max_grid_patches`, not `max_patch_count`. Today `max_patch_count` limits nothing and only enters `cache_key` (VERIFIED by grep).
  - The accepted-count semantics keep CMU-1 valid: `mc=5000`, 22 912 candidates, 4 524 accepted.
  - Phase 6 maps this error to `X_QC_GRID_CAP`. Phase 7 consumes it.
- **D-12 Backend.**
  - `PatchExtractionParams` (`schemas/tissue.py:77-91`) gains `mpp_tolerance: float = Field(default=0.05, ge=0.0, le=0.10)`.
  - `_to_ai_config` (`patch_service.py:261-275`) passes it through.
  - `generate_grid_preview` (`:97-112`):
    - catches `PatchCountLimitError` **before** `ValueError` and raises the new `app.errors.PatchCountLimitExceededError` (code `patch_count_limit_exceeded`, 422);
    - computes the id with `mpp_tolerance_applied=result.mpp_tolerance_applied`.
  - `PatchGridPreviewResponse` and `PatchExtractionResponse` gain `effective_mpp_x/y: float | None = None` and `mpp_tolerance_applied: bool = False`.
  - The TS types in `api.ts` gain the matching optional fields. No UI change is required.
- **D-13 Batch consistency.** `experiments/prepare_features.py:70` computes the ID **before** the grid. It must call `resolve_level0_footprint(patch_cfg, mpp_x, mpp_y, downsamples)` first and pass `mpp_tolerance_applied`, so that the backend and batch paths produce the same `ext_` for the same slide and config. No CLI flag is added (Phase 7 D-05 owns `--mpp-tolerance`). The dataclass default of 0.05 already applies.

### C. No paths in API responses (HYG-03)
- **D-14** Delete `output_dir` from `PatchExtractionResponse` (`routes/patches.py:26`, `:86`) and from the TS `PatchExtractionResponse` (`api.ts:182`). `ProcessingPanel.tsx:286-292` shows only `patch_count` and `extraction_id`.
- **D-15** Delete `data_dir` from `HealthResponse` (`schemas/slides.py:28`, `routes/slides.py:25`) and from the TS `HealthResponse` (`api.ts:32`). No component calls `fetchHealth`. Playwright only waits for a 200 (`global.setup.ts:69`).
- **D-16** Tests read files through `settings.processed_dir / slide_id / extraction_id` instead of the response.

### D. Spike framework (all SPK)
- **D-17 Layout (not product code; nothing in `src/` imports it).** Under `experiments/spikes/`:
  - `README.md`, `requirements-spikes.txt`, `spikelib.py`, `ollamalib.py`;
  - `spike_llm_runtime.py`, `spike_embedder_runtime.py`, `spike_qdrant_memory.py`, `spike_timm_encoders.py`, `spike_gdc_download.py`, `spike_weasyprint_vi.py`, `build_estimates_ledger.py`;
  - `fixtures/{llm_prompt_en.json, llm_prompt_vi.json, embed_texts.json}` — synthetic, student-written, `"synthetic": true`, no copyrighted text.

  Scripts put their own directory (and `experiments/` for `prepare_features`) on `sys.path`. Run them from the repo root with `src/backend/.venv/bin/python`. Tests add `experiments/spikes` to `sys.path`.
- **D-18 Envelope `spike-result/1.0`**:
  `{schema, spike_id: "SPK-0n", name, honesty_level: "REAL-VERIFIED"|"BLOCKED", blocked_reason?, measured_at (UTC ISO), git: {commit, dirty}, host: {platform, cpu_model, logical_cpus, ram_total_bytes, gpu_name, gpu_total_mib, nvidia_driver}, software: {python, packages{...via importlib.metadata}, ollama_version?}, conditions: {gpu_used_mib_before, mem_available_bytes_before, swap_used_bytes_before, notes[]}, results: {...}, decision: {...}|null, unverified: [], notes: []}`.
  - `spikelib` API (torch-free):
    - `host_snapshot()`, `git_info(repo)`, `gpu_used_mib()` (`nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits`);
    - `meminfo()` (`/proc/meminfo`), `vmstat_pswpout()`, `ollama_process_rss()` (sums VmRSS/RssAnon/RssFile over `/proc/*/comm` starting "ollama");
    - `ResourceSampler(interval_s=0.5)`, a context manager giving min MemAvailable, max GPU MiB, pswpout delta and max Ollama RSS;
    - `percentiles(xs, (50, 95))`, `cosine_stats(a, b) -> {n, min, p01, mean}`;
    - `sanitize(obj)`, which raises `SanitizeError` under the D-04 rules;
    - `make_envelope(...)`, and `write_result(path, env)` (sanitize → `json.dumps(indent=2, sort_keys=True)` → tmp + `os.replace`).
- **D-19 Installs.**
  - `experiments/spikes/requirements-spikes.txt` pins `timm==1.0.30`, `qdrant-client==1.19.1` and `weasyprint==70.0` (PyPI versions verified by research on 2026-09-28).
  - Install sequence: `pip install --dry-run -r …` → review that `torch==2.14.0+cu130`, `torchvision 0.29.0+cu130`, `numpy 2.5.3` and `pydantic 2.13.5` do **not** change → real install into `src/backend/.venv`.
  - **`src/ai/pyproject.toml` is not edited.** The owning phases declare the extras (08 `[ml]` timm, 12/14 `[rag]` qdrant-client, 15 `[report]` weasyprint).
- **D-20 Measurement hygiene.** Measurement sessions are serialized, in this order:
  1. SPK-01;
  2. SPK-02 embedder;
  3. unload everything;
  4. SPK-03;
  5. SPK-04 and SPK-05 (CPU and network), which never overlap SPK-01/02 timing.

  Preflight rules:
  - Each GPU spike refuses to run when a non-Ollama GPU use exceeds 1 024 MiB, or when MemAvailable < 3.5 GiB. It warns below 4.5 GiB.
  - SPK-03 also requires `torch.cuda.mem_get_info()` free ≥ 2 GiB (VISION §7.3) and `/api/ps` to be empty. It is `--unload-ollama` opt-in, otherwise it aborts with instructions.
  - Unloading a model the user loaded (e.g. `qwen3:30b-a3b…`) is logged as a warning in `notes`.
  - A failure is written as `honesty_level: "BLOCKED"` with a reason, never as a fabricated number.
- **D-21** Prompt and embedding content is a synthetic fixture: the numbers are runtime measurements only, and the JSON says so (`"content": "synthetic fixture; runtime measurement only"`). Derived numbers carry `"derived": true` plus a formula.

### E. SPK-01 — Qwen2.5-7B runtime (GENERATION §2, §14 LLM-0; R-15)
- **D-22 CLI:** `spike_llm_runtime.py --model qwen2.5:7b-instruct-q4_K_M --expect-digest 845dbda0ea48ed749caafd9e6037047aa19acfcfd82e704d7ca97d631a0b697e [--ollama-url http://127.0.0.1:11434] [--threads auto,4,8,12] [--overflow-test] [--cpu-only-test] [--repeat-penalty-test] --out experiments/benchmarks/llm_runtime.json`.
  - A missing model or an unreachable server gives BLOCKED.
  - A digest mismatch gives BLOCKED unless `--allow-digest-mismatch`, which is recorded.
  - `/api/tags` digest vs the registry manifest digest is **UNVERIFIED** as identical. Record both, with the `sha256:` prefix normalised.
- **D-23 Request options (the same as Phase 13 `RunnerOptions`/sampling).**
  - `/api/chat`, `stream: true`, `keep_alive: "10m"`;
  - `options: {num_ctx, num_batch: 512, temperature: 0, seed: 42, top_k: 20, top_p: 0.8, repeat_penalty: 1.0, num_predict}`, plus `num_thread` only in the sweep; `num_gpu` is never sent;
  - `format` = inline JSON schema for structured runs;
  - `ollamalib` has no pull method (the ADR-28 rule, tested).
- **D-24 Matrix.**
  - (1) Preflight: version, tags, digest, ps, `systemctl show ollama -p Environment` (`OLLAMA_*`), baseline GPU/RAM/swap.
  - (2) Cold at `num_ctx` 8192 with the ≈2.5k-token EN fixture and `num_predict` 450.
  - (3) Warm at 8192: 3 runs with distinct suffixes.
  - (4) Unload, then 4096: 1 cold + 2 warm.
  - (5) `num_thread` sweep {auto, 4, 8, 12} at 8192: reload + 2 warm each.
  - (6) Structured output + streaming: cite enum `["M1","E1".."Ek"]` for k ∈ {3, 5, 8} × 3 runs, `num_predict` 300.
  - (7) Determinism: 3 identical runs → `sha256(message.content)` and `eval_count`.
  - (8) VI fixture: 2 warm runs.
  - (9) Unload `POST /api/generate {"model": m, "keep_alive": 0}` → poll `/api/ps` every 250 ms → `ps_empty_s`, then poll `nvidia-smi` until ≤ baseline + 64 MiB → `vram_recovered_s` (timeout 30 s).
  - Optional (10)–(12):
    - `--overflow-test`: ≈9.5k tokens at `num_ctx` 8192 → `truncation_behaviour ∈ {truncated_silently, error, unknown}`, which feeds Phase 13 D-20;
    - `--cpu-only-test`: `num_gpu: 0`, only if MemAvailable ≥ 6.5 GiB;
    - `--repeat-penalty-test`: 1.05.
- **D-25 Metrics.**
  - `ttft_s` = client wall time to the first non-empty `message.content` chunk.
  - `load_s` = `load_duration`/1e9.
  - `prefill_tok_s` = `prompt_eval_count/prompt_eval_duration`; `decode_tok_s` = `eval_count/eval_duration`.
  - `/api/ps`: `size`, `size_vram`, `gpu_fraction`, raw JSON.
  - `layers_offloaded` from `journalctl -u ollama` if readable, else null with a reason.
  - `ollama_rss_{vm,anon,file}_bytes`, `mem_available_min_bytes`, `swap_out_pages_delta`, `gpu_used_mib_peak`.
  - `json_valid_rate`, `enum_valid_rate` (a minimal validator for this schema; pydantic allowed), `chunks_count`, `first_chunk_s`.
  - `deterministic: bool`, and `reload_detected` (a warm `load_s` > 1 s).
  - `recommended_num_thread` = the argmax only if it beats auto by ≥ 5 %, otherwise null (omit). This feeds Phase 13 `WSI_LLM_NUM_THREAD`.
  - Derived: `est_report_s = 2600/prefill + 450/decode (+cold_load if cold)` and `est_followup_s = 2000/prefill + 300/decode`.
- **D-26 Decision (R-15), written to `decision`.**
  - **BLOCKED** if the model is missing, the digest mismatches, Ollama is unreachable, or `size_vram == 0` with the GPU free (`ollama_no_gpu`).
  - **GO** if, at 8192 warm, `decode_tok_s` median ≥ 2.0 AND `swap_out_pages_delta` ≤ 2 560 (10 MiB) over the measured runs AND `enum_valid_rate == 1.0` AND `json_valid_rate ≥ 0.9`.
  - Otherwise **FALLBACK**, re-running the spike after a user-approved pull:
    - on swap or RAM failure, try `qwen2.5:7b-instruct-q4_K_S` first;
    - on decode < 2 tok/s, try `qwen2.5:1.5b-instruct` (Apache-2.0);
    - never Qwen2.5-3B (Qwen Research licence).

    The fallback output goes to `llm_runtime_<tag-slug>.json`. `llm_runtime.json.decision` names the chosen tag and the measured digest.
  - `OLLAMA_KV_CACHE_TYPE=q8_0` (Q-I) is offered only when swap is the sole failure, with user approval.
  - `recommended = {num_ctx: 8192, num_thread, kv_cache_type, keep_alive_after_job: "10m"}`.
- **D-27** ADR-28 and ADR-29 (see K).

### F. SPK-02 — embedder and qdrant `:memory:` (RETRIEVAL §4.3, §12 S1–S3; R-13)
- **D-28** `spike_embedder_runtime.py --model bge-m3:567m --expect-digest-prefix 790764642607 --llm-model qwen2.5:7b-instruct-q4_K_M --out experiments/benchmarks/embedder_runtime.json`.
  - Body: `{"model", "input": [...], "truncate": false, "keep_alive": "0"|"5m", "options": {"num_gpu": 0}}`.
  - Measures:
    - cold CPU, 3× with an unload between (`cold_ms`, `load_duration`);
    - warm CPU, 20 queries of ≤ 64 tokens (p50/p95);
    - a batch of 16 × ≈320-token texts (`batch_ms`, `per_item_ms`);
    - batched-vs-single cosine (CPU) and CPU-vs-GPU cosine (default placement), each `cosine_stats` over 16 texts (target min ≥ 0.999);
    - dim = 1024 and L2 norm ≈ 1;
    - co-residency: Qwen warm (a short chat), then an embed with `num_gpu: 0` → `/api/ps` before/after gives `num_gpu0_honoured` (bge `size_vram == 0`), `qwen_evicted`, `qwen_size_vram_before/after`, MemAvailable min and swap delta;
    - a `truncate:false` overflow (≈10k tokens) → `http_status`, `error_head` (200 chars).
  - The full bge-m3 digest measured here becomes the pin.
- **D-29** `spike_qdrant_memory.py --points 2000 [--points-extra 5000] --dim 1024 --queries 200 --seed 0 --out experiments/benchmarks/qdrant_memory.json`.
  - Setup: random unit float32 vectors plus payloads `{chunk_id, source_id (20 values), applicable_labels, topic (8), section, language}` → `vectors.npy` (`allow_pickle=False`) + `chunks.jsonl` in a temp dir.
  - Times:
    - `import_s`;
    - `hydrate_from_files_s`, broken down into load, `QdrantClient(location=":memory:")`, `create_collection(VectorParams(1024, COSINE))` and `upload_points(batch_size=256)`, with point IDs `uuid5(NS, chunk_id)`;
    - `query_points(limit=20, with_payload=True)` unfiltered, and filtered with `MatchAny` on `source_id`/`applicable_labels`/`topic`, both p50/p95.
  - Also records `exact_top1_agreement` against a numpy brute force (expected 1.0), `rss_delta_mb`, and `torch_in_sys_modules_after_import` (must be false).
- **D-30** ADR-30 (see K).

### G. SPK-03 — timm encoders (VISION §2.5, §7; R-05, R-06)
- **D-31 `spike_timm_encoders.py fetch --dest data/models/encoders --accept-license cc-by-nc-4.0`.** Pinned table (R-05; CODEBASE §2.4):

  | encoder_id | timm name | revision | sha256 | bytes | licence |
  |---|---|---|---|---|---|
  | `convnextv2_tiny_in22k_imagenet` | `convnextv2_tiny.fcmae_ft_in22k_in1k` | `b1dd46230e80bf4cc3fa0c3c905db2c3ec53a817` | `6652fd90fc9c23977659e58515778e16fbbcd43f0b01fc693089cebe6d64c2a9` | 114 561 694 | CC-BY-NC-4.0 |
  | `swin_tiny_in22k_imagenet` | `swin_tiny_patch4_window7_224.ms_in22k_ft_in1k` | `d80a6aa3419a7f825d780d7dfe7fbf78f4a65039` | `ccf222293c0b68831517657388e1adbb58094d6cf7c65938abd37f7bf782aa1f` | 114 286 722 | MIT |

  - URL form: `https://huggingface.co/timm/<name>/resolve/<rev>/model.safetensors`. Target: `data/models/encoders/<encoder_id>/model.safetensors`, which is Phase 8 D-16's layout, so Phase 8 `weights accept` adopts the file.
  - The NC licence without `--accept-license cc-by-nc-4.0` → exit 3 **before any network access**.
  - Download with `torch.hub.download_url_to_file(url, tmp, hash_prefix=<full sha>)` (the `weights.py:42-44` pattern). If the HF 302 redirect is not followed (UNVERIFIED), fall back to a streamed `urllib.request` with sha256 + size + `os.replace`. Record `download_method` and `redirect_followed`.
  - The spike does **not** write `LICENSE_ACCEPTED.json`; that is Phase 8 D-14.
- **D-32 `run --weights-dir data/models/encoders --slide data/raw/CMU-1.svs --manifest data/processed/slide_f1b85e66658ec8c9/ext_8517d0cebf0b6e74 --out experiments/benchmarks/timm_encoders.json`.**
  - (a) Versions: timm, torch, safetensors, huggingface_hub.
  - (b) Offline load with `HF_HUB_OFFLINE=1` and `socket.socket` patched to raise: `timm.create_model(name, pretrained=True, pretrained_cfg_overlay={"file": path})` (strict) → `reset_classifier(0)`. Output `[B,768]`, plus `head_equivalence_max_abs_diff` between `model(x)` and the manual pre-logits (ConvNeXtV2 `forward_head(forward_features(x), pre_logits=True)`; Swin `forward_features(x).mean((1,2))`). This resolves CODEBASE §6.
  - (c) Golden-like reference with Phase 8 D-12's recipe: seed 1234, uint8 `[2,3,256,256]`, torch bicubic antialias → 224, ImageNet normalisation, CPU fp32 → per-row L2 norms, sum and `first8` of row 0. It is labelled a spike-local cross-check.
  - (d) GPU-only microbench (uint8 on GPU → resize → forward), bs 32/64, single and dual same-batch → p/s and peak alloc MiB. Compare with the VISION §7.1 reference-implementation numbers (timm GRN ±15 % was UNVERIFIED).
  - (e) **Real extractor path.** Build a spike-local `EncoderSpec(...)` with `PreprocessingConfig(224, "bicubic", IMAGENET_MEAN, IMAGENET_STD)` (no new fields; CPU PIL resize) → `Encoder(spec, module, device, sha)` (`encoder.py:64-81`) → `extract_features(...)` (`extractor.py:105-115`) into a temp `processed_dir`, fp16 auto, bs 32, `num_workers` 2 and 4. Run it for resnet (baseline re-check), ConvNeXtV2 and Swin, recording `patches_per_second`, `main_process_wait_for_data_seconds`, `read_wait_share`, `peak_gpu_memory_allocated_bytes`, `process_peak_rss_bytes` and `encode_seconds`.
  - (f) Precision parity on the first 256 CMU-1 rows (same tensors): fp16-vs-fp32 and bf16-vs-fp32 `cosine_stats` per encoder, with `meets_min_0999` (rule = the minimum over patches, matching Phase 8 D-17).
- **D-33** Nothing is written to `data/processed/`. If the spike's temp manifests or caches are ever persisted, their identity fingerprints will differ from Phase 8's (which adds `antialias`/`resize_backend`); that is expected and documented.

### H. SPK-04 — GDC download and OpenSlide (DATASET §4.1, §5.1; Phase 6 D-32..D-34)
- **D-34 `spike_gdc_download.py select --out data/raw/tcga_nsclc/_spike/selection.json [--include-20x] [--max-probes 20] [--max-slide-gib 1.5]`.** It records `/status` `data_release`, then uses the DATASET §1.1 filter to pick:
  - **A (J2K):** the DX SVS of case `TCGA-05-4249` (J2K/KDU MIRAX, MPP 0.2325 per DATASET §4.1). If it is not J2K or too large, take the smallest-first probed file whose `ImageDescription` contains `J2K`.
  - **B (Aperio JPEG 40×):** the smallest-first probed file with JPEG compression and MPP < 0.30. The probed file `f28b9a47-68b8-4549-abfd-06e3038dad7b` (230 713 723 B) is a candidate. Its compression is UNVERIFIED.
  - **C (optional, `--include-20x`):** the smallest with MPP ∈ [0.500, 0.530].

  The header probe is 4 Range reads (TIFF header → IFD → `ImageDescription`). If no J2K is found, record BLOCKED(`no_j2k_candidate`).
- **D-35 `download --selection … --data-dir data/raw --interrupt-at-mib 64 --max-total-gib 2.5`.**
  - Stream to `data/raw/tcga_nsclc/slides/<file_id>/<file_name>.part` in 8 MiB chunks.
  - Deliberately close the connection at 64 MiB, then resume with `Range: bytes=<len>-`. Require 206 and parse Content-Range with `^(?:bytes\s+)?(\d+)-(\d+)/(\d+|\*)$` (Phase 6 D-34).
  - Verify MD5 == metadata `md5sum` == `Content-MD5`, then `os.replace` → sidecar `.verified.json` = `{gdc_file_id, file_name, md5, size, gdc_data_release, verified_at, downloader: "spike/1"}`. This is Phase 6 D-32's schema, so Phase 6 skips or adopts the file.
  - Guards: disk free ≥ size × 1.1, max total 2.5 GiB. HEAD returns 400 (informational).
  - Local results go to `data/raw/tcga_nsclc/_spike/download_results.json`.
- **D-36 `report --selection … --data-dir data/raw --out experiments/benchmarks/gdc_download.json`.** Per slide role:
  - network: `ttfb_s`, `mb_s_overall`, `mb_s_p50_10s`, `resume_http_status`, `content_range_raw`, `resume_offset_ok`, `md5_ok`, `content_md5_matches`;
  - OpenSlide: open ok, vendor, levels, downsamples, `mpp_x/y`, objective-power, compression, `thumbnail_s`;
  - `prepare_manifest(...)` (target 0.5, 256, mtf 0.1, into a temp dir) → `grid_candidates`, `tissue_patches`, `footprint`, `mpp_tolerance_applied`, `effective_mpp`;
  - `ManifestPatchDataset` read rate (the Phase 3 path including the 512²→256 LANCZOS, `benchmark_feature_extraction.py:44-53` pattern) at `num_workers` 0/2/4 on 512 patches;
  - a raw `read_region` 512² decode rate.

  The JSON carries roles and GDC UUIDs only, with no file names or barcodes (D-04).

### I. SPK-05 — WeasyPrint VI (REPORT-UI §6; Phase 15 D-49/D-50)
- **D-37 `spike_weasyprint_vi.py --out experiments/benchmarks/weasyprint_vi.json`.** The parent spawns `--child` in a subprocess; the child renders, asserts `"torch" not in sys.modules`, and prints JSON.
  - Fonts: system `/usr/share/fonts/truetype/noto/NotoSans-{Regular,Bold}.ttf` and `NotoSansMono-Regular.ttf` (sha256 prefixes `89c3c497f618fdaa`, `e83493c945848ecd`, `6b692c4b6d15ccf5`, measured), embedded as `data:font/ttf;base64,` `@font-face` URIs.
  - Content: the title "AI Screening Support Report", the VI line "Báo cáo hỗ trợ sàng lọc bằng AI" (wording UNVERIFIED), an NFD-input paragraph normalised to NFC, and an `@page` footer with `counter(page)`/`counter(pages)`.
  - A custom `url_fetcher` allows only `data:` (delegating to WeasyPrint's default). It refuses a probe `https://example.invalid/x.png` and a `file:` link. Record `fetcher_api` (the v70 form, UNVERIFIED), `refused_count == 2` and `render_ok_with_refusals`.
  - Checks: `pdffonts` → `only_embedded_noto_subsets` (every row `emb yes`, `sub yes`, name `^[A-Z]{6}\+NotoSans`). `pdftotext -enc UTF-8` → `vi_roundtrip_ok` (NFC compare).
  - Measures: `render_ms_1p`, `render_ms_5p`, pages, `child_peak_rss_mb`, and the WeasyPrint and Pango versions.

### J. Estimates ledger
- **D-38** `build_estimates_ledger.py --out experiments/benchmarks/estimates_ledger.json` (schema `estimates-ledger/1.0`). Each entry is `{id, quantity, planning_value, source_ref, status ∈ measured|derived|deferred|analytic, measured_value?, evidence?: "<file>#<json-pointer>", deferred_to?, honesty_level}`. Entries:
  - patches/slide (partial from A/B/C → deferred Phase 7 BAS-01);
  - triple-pass cohort extraction (derived from SPK-03 → Phase 8 ENC-05);
  - Qwen decode, prefill and cold load (measured SPK-01);
  - report and follow-up latency (derived SPK-01 → Phase 17 EVR-05);
  - expected AUC (deferred Phases 7/16);
  - detectable ΔAUROC and test CI (analytic);
  - corpus v1 size (deferred Phase 11 KB-06);
  - embed latency, qdrant hydration, GDC MB/s, J2K decode rate, WeasyPrint render time, timm GRN speed and fp16 cosine (measured).

### K. ADRs and docs
- **D-39** ADRs are appended to `docs/DECISIONS.md` under "## Decisions for milestone v1.0 (Phase 4)", in the existing format (Decision / Rationale / Trade-off / Revisit if). **ADR-25 is reserved for Phase 14.**
  - **ADR-26** Repository data boundary: `/data/*`, anchored `/lib/`, benchmark JSON policy.
  - **ADR-27** MPP tolerance and explicit patch-count limits (amends ADR-15; identity rule D-08).
  - **ADR-28** "Ollama as an external, digest-pinned runtime" (Q-E default):
    - the store stays at Ollama's default location outside `data/`, and `OLLAMA_MODELS` is untouched;
    - the app and spikes never call `/api/pull`; the user pulls;
    - pins are tag + full digest in code; the tested server version is 0.32.4, and the spike is re-run on upgrade.
  - **ADR-29** LLM runtime go/fallback with the SPK-01 numbers, tag, digest, `num_ctx` 8192, `num_thread` and KV type.
  - **ADR-30** Retrieval runtime: the bge-m3:567m full-digest pin, the CPU query-time placement (or the "embed before LLM load" ordering if `num_gpu:0` is not honoured) and the qdrant-client 1.19.1 `:memory:` numbers.

  ADR-29/30 are "Accepted — evidence: <json>", or "Proposed — BLOCKED: <reason>".
- **D-40 Docs updated:**
  - `docs/TODO.md`: tick `:85` and add a Phase 4 section with levels;
  - `docs/DEV_GUIDE.md`: data policy, a spike install/run section, a "Local LLM runtime (Ollama)" section with the pull commands and digests, and test counts;
  - `AGENTS.md`: the data line and the test counts;
  - `experiments/README.md`: the `spikes/` and benchmark JSON rows;
  - `docs/ARCHITECTURE.md` §On-disk artifacts: the `data/*` note and the manifest `resolution` block;
  - `docs/phase4-report.md`: Vietnamese summary with honesty labels, matching the phase2/3 report practice.
- **D-41** `test_api_process_does_not_import_torch` (`test_analysis_api.py:178-196`) also asserts that `timm`, `qdrant_client` and `weasyprint` are absent from `sys.modules`, because Phase 4 installs them into the API venv. Phase 14 SVC-06 completes the guard.

### Claude's Discretion
- Exact message wording and the `required` computation in `PatchCountLimitError` (an analytic count or "> limit").
- The contents of the synthetic prompt and embedding fixtures (≈2.5k-token EN prompt, 8 evidence items, VI variant). JSON key names inside `results` beyond those listed above.
- Whether `ProcessingPanel` shows an "MPP tolerance applied (0.5023 µm/px)" note; this is optional and must not change vitest counts.
- Sampler interval; number of warm repetitions beyond the minimums; extra optional SPK-01 probes (special-token literals, cancel-on-disconnect).
- The `docs/phase4-report.md` structure; the order of ADR paragraphs.
</decisions>

<plan_breakdown>
## Plan Breakdown
Variables used below: `REPO="/media/Data/MyDocuments/D/Lecture/SE374_ComputerVisionInMedical/02. project/wsi-cancer-subtyping"`, `PY="$REPO/src/backend/.venv/bin/python"`.

### 04-01 — Repo hygiene: `.gitignore`, `lib/` scope, path leaks, data-listing test, spike scaffolding
- **Objective:** Close the `data/` leakage and the path leaks before any download or corpus fetch. Provide the shared spike envelope and the JSON hygiene guard.
- **Requirements:** HYG-01, HYG-03 (plus the D-17/D-18 framework used by SPK-01..05).
- **Files:**
  - modify `.gitignore`;
  - modify `src/backend/app/api/routes/patches.py`, `src/backend/app/api/routes/slides.py`, `src/backend/app/schemas/slides.py`, `src/frontend/src/services/api.ts`;
  - modify `src/backend/tests/{test_patch_api.py, test_api_slides.py, test_phase2_real_svs.py, test_analysis_api.py}`;
  - create `src/backend/tests/test_repo_hygiene.py`, `experiments/spikes/{README.md, requirements-spikes.txt, spikelib.py}`, `experiments/tests/{test_spikelib.py, test_benchmark_json_hygiene.py}`;
  - modify `docs/DECISIONS.md` (ADR-26), `docs/TODO.md`, `docs/DEV_GUIDE.md`, `AGENTS.md`, `experiments/README.md`.
- **Tasks:**
  1. Rewrite `.gitignore` per D-01/D-02. Verify with `git check-ignore -v` on the D-03 paths and `git ls-files data/` → `data/raw/README.txt` only.
  2. Write `test_repo_hygiene.py` (D-03) and verify it is green.
  3. Remove `output_dir`/`data_dir` (D-14/D-15) and switch the tests to `settings.processed_dir` (D-16). Verify with pytest and `npx tsc --noEmit`.
  4. Extend the import guard (D-41) and verify it is green.
  5. Write `spikelib.py` + `requirements-spikes.txt` + README (the approvals list) + tests, and verify.
  6. Write ADR-26 and the doc updates; review.
- **Tests to add:**
  - `test_repo_hygiene.py`:
    - `test_git_ls_files_data_lists_only_readmes`;
    - `test_data_artifacts_are_ignored[…15 paths]`;
    - `test_data_raw_readme_not_ignored`;
    - `test_source_paths_not_ignored[…10 paths]`;
    - `test_root_build_artifacts_still_ignored`.
  - `test_patch_api.py`:
    - `test_extract_response_has_only_ids_and_counts` (the exact key set `{extraction_id, slide_id, patch_count, total_candidates, accepted_count, rejected_count}` at this stage);
    - `test_no_filesystem_paths_in_phase2_json_responses` (walk the JSON of health, slides, slide, tissue-mask, preview, extract and patch-extractions; no string contains `str(tmp_path)`, the data dir or the processed dir).
  - `test_api_slides.py::test_health` asserts `"data_dir" not in body`.
  - `test_spikelib.py`:
    - `test_envelope_required_keys`;
    - `test_sanitize_rejects_absolute_posix_path`, `test_sanitize_rejects_windows_path`, `test_sanitize_rejects_tcga_barcode`;
    - `test_sanitize_allows_api_paths_uuids_and_relative_paths`;
    - `test_host_snapshot_excludes_hostname_and_user`;
    - `test_write_result_atomic_roundtrip`;
    - `test_percentiles_and_cosine_stats`.
  - `test_benchmark_json_hygiene.py`:
    - `test_benchmark_json_files_have_no_paths_or_barcodes`;
    - `test_spike_results_have_valid_envelope`.
- **Verify:**
  - `cd "$REPO" && git ls-files data/ && git check-ignore -v data/knowledge/x data/indexes/rag/x data/assistant/a.sqlite3; git check-ignore src/frontend/src/lib/x.ts || echo "not ignored (ok)"`
  - `cd "$REPO/src/backend" && .venv/bin/python -m pytest -q`
  - `cd "$REPO/experiments" && ../src/backend/.venv/bin/python -m pytest tests -q`
  - `cd "$REPO/src/frontend" && npx vitest run && npx tsc --noEmit && npx vite build && npx playwright test`
- **Done when:**
  - `git ls-files data/` prints only `data/raw/README.txt`;
  - no JSON response contains a path;
  - every suite is green (vitest 16, Playwright 1 unchanged);
  - ADR-26 is present.
- **Wave:** 1. It must precede every other plan and any download.

### 04-02 — MPP tolerance and explicit patch-count limits, with ID regression pins
- **Objective:** Make 20× TCGA slides (MPP 0.5005–0.5263) extractable in `target_mpp=0.5` without changing any existing extraction ID, manifest fingerprint or feature ID. Replace silent truncation with explicit errors.
- **Requirements:** HYG-02.
- **Files:**
  - modify `src/ai/wsi_ai/imaging/{patch_extraction.py, patch_sampling.py, patch_manifest.py}`;
  - modify `src/backend/app/{schemas/tissue.py, schemas/analysis.py, services/patch_service.py, api/routes/patches.py, errors.py}`;
  - modify `experiments/prepare_features.py` (`prepare_manifest` only);
  - modify `src/frontend/src/services/api.ts` (optional fields);
  - modify `src/ai/tests/{test_patch_extraction.py, test_patch_manifest.py}` and `src/backend/tests/{test_patch_api.py, test_phase2_real_svs.py}`;
  - create `experiments/tests/test_prepare_manifest_tolerance.py`;
  - update `docs/DECISIONS.md` (ADR-27), `docs/ARCHITECTURE.md`.
- **Tasks:**
  1. **Test-first:** add the D-08 golden tests. They must pass on the **unchanged** code.
  2. Add `FootprintResolution`, `resolve_level0_footprint`, the tolerance field, validation and constants (D-05..D-07). Verify the unit tests.
  3. Apply the identity rule to `cache_key`, `compute_extraction_id` and `_config_to_dict`/`read_config` (D-08). Verify that the goldens are still green.
  4. Add the `PatchGridResult` fields and `PatchCountLimitError` for both limits (D-09, D-11). Replace `test_max_patch_count_limit` (`test_patch_extraction.py:275-285`).
  5. Add the manifest `resolution` block and summary field (D-10).
  6. Backend params, error, responses and id call (D-12). Verify with pytest (the tests monkeypatch `app.services.patch_service._get_mpp`, because OpenSlide 3.4.1 generic-tiff exposes no MPP from TIFF resolution tags or from an uncompressed Aperio-like description, VERIFIED).
  7. Tolerance-aware ID in `prepare_manifest` (D-13).
  8. Real CMU-1 regression.
  9. ADR-27 and docs.
- **Tests to add:**
  - wsi_ai `TestMppTolerance`:
    - `test_mpp_0_5023_accepted_with_default_tolerance`, `test_mpp_0_5005_accepted`;
    - `test_tolerance_zero_is_strict`, `test_outside_tolerance_rejected`, `test_edge_of_tolerance`;
    - `test_not_applied_for_cmu1_mpp`, `test_not_applied_for_40x`;
    - `test_anisotropic_axis_clamp`, `test_native_level_ignores_tolerance`, `test_allow_upsampling_keeps_legacy_behaviour`;
    - `test_invalid_tolerance_raises`, `test_compute_level0_footprint_wrapper_unchanged`.
  - wsi_ai `TestExtractionIdentityRegression`:
    - `test_cache_key_golden_native_cmu1`, `test_extraction_id_golden_cmu1`, `test_extraction_id_golden_synthetic`, `test_extraction_id_golden_target_mode_not_applied`;
    - `test_cache_key_includes_tolerance_only_when_applied`;
    - `test_config_dict_unchanged_when_not_applied` (the exact 11-key dict), `test_config_dict_records_tolerance_when_applied`.
  - wsi_ai `TestPatchLimits`:
    - `test_candidate_cap_raises`, `test_candidate_cap_exact_limit_ok`;
    - `test_accepted_cap_raises`, `test_accepted_cap_exact_limit_ok`;
    - `test_grid_result_reports_tolerance_and_effective_mpp`.
  - `test_patch_manifest.py`:
    - `test_resolution_block_written_not_in_fingerprint`;
    - `test_manifest_without_resolution_block_loads`;
    - `test_tolerance_manifest_extraction_config_has_mpp_tolerance`.
  - backend:
    - `test_preview_target_mpp_within_tolerance`, `test_preview_target_mpp_outside_tolerance_is_422`, `test_preview_strict_when_tolerance_zero`;
    - `test_extract_patch_count_limit_is_422` (code `patch_count_limit_exceeded`);
    - `test_extract_under_tolerance_writes_resolution_block`, `test_extraction_id_unchanged_for_native_request`;
    - real (R): `test_phase2_real_svs.py::test_cmu1_extraction_id_and_fingerprint_unchanged`. It POSTs the default tissue mask; if `mask_id != "mask_bca7cc324f46078c"` it skips with the reason "CMU-1 file version differs from pinned artifact". It then extracts native L0/mtf 0.1/`max_patch_count` 5000 and asserts `extraction_id == "ext_8517d0cebf0b6e74"` and `load_patch_manifest(dir).fingerprint == "a66ef456f166426b869a14c942ed0ab4f5ed415b3efa661bd73c9668b3fb33da"`, which equals `feat_4f087f39734f8c14`'s `identity.manifest_fingerprint`.
  - experiments:
    - `test_prepare_manifest_id_consistent_under_tolerance` (an OpenSlide proxy reporting MPP 0.5023 on a synthetic TIFF);
    - `test_prepare_manifest_legacy_id_when_not_applied`.
- **Verify:**
  - `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest -q tests/test_patch_extraction.py tests/test_patch_manifest.py && ../backend/.venv/bin/python -m pytest -q`
  - `cd "$REPO/src/backend" && .venv/bin/python -m pytest -q && .venv/bin/python -m pytest -q tests/test_phase2_real_svs.py -rs`
  - `cd "$REPO/experiments" && ../src/backend/.venv/bin/python -m pytest tests -q`
  - `cd "$REPO/src/frontend" && npx tsc --noEmit && npx vitest run`
- **Done when:**
  - the goldens pass before and after the change;
  - the real CMU-1 test passes, not skipped;
  - a 0.5023 slide extracts with `mpp_tolerance_applied: true` and `effective_mpp 0.5023` recorded;
  - both caps raise;
  - ADR-27 is present.
- **Wave:** 2, after 04-01 (it shares `routes/patches.py`, `test_patch_api.py` and `test_phase2_real_svs.py`). It runs in parallel with 04-03/04-04 code work, and precedes 04-04's slide-C report.

### 04-03 — LLM, embedder and qdrant spikes (SPK-01, SPK-02) → benchmark JSON + ADR-28/29/30
- **Objective:** Turn the Qwen2.5-7B, bge-m3 and qdrant `:memory:` unknowns into measured facts and a recorded go/fallback decision.
- **Requirements:** SPK-01, SPK-02.
- **Files:**
  - create `experiments/spikes/{ollamalib.py, spike_llm_runtime.py, spike_embedder_runtime.py, spike_qdrant_memory.py, fixtures/llm_prompt_en.json, fixtures/llm_prompt_vi.json, fixtures/embed_texts.json}`;
  - create `experiments/tests/{test_spike_llm_logic.py, test_spike_retrieval_logic.py}`;
  - outputs: `experiments/benchmarks/{llm_runtime.json, embedder_runtime.json, qdrant_memory.json}` (+ `llm_runtime_<slug>.json` on fallback);
  - modify `docs/DECISIONS.md` (ADR-28/29/30), `docs/DEV_GUIDE.md`.
- **Tasks:**
  1. ADR-28 (policy; the Q-E default), `ollamalib` and the logic tests (offline).
  2. `spike_llm_runtime.py` (D-22..D-26) with its pure decision/rate functions tested.
  3. **[USER]** `ollama pull qwen2.5:7b-instruct-q4_K_M` + `ollama pull bge-m3:567m`; close heavy apps.
  4. Run SPK-01 → `llm_runtime.json`. Verify with the hygiene test and `jq .decision`.
  5. On FALLBACK: **[USER]** pull the fallback tag, re-run, and record.
  6. `spike_embedder_runtime.py` (D-28) → run → `embedder_runtime.json`.
  7. **[USER]** approve `pip install -r experiments/spikes/requirements-spikes.txt` (after a dry-run). `spike_qdrant_memory.py` (D-29) → run → `qdrant_memory.json`.
  8. Fill ADR-29/30 from the JSON; update DEV_GUIDE.
- **Tests to add:**
  - `test_spike_llm_logic.py`:
    - `test_rates_from_final_chunk`, `test_cite_enum_schema_shape`, `test_validate_structured_output_detects_enum_violation`;
    - `test_decision_go`, `test_decision_fallback_slow_decode`, `test_decision_fallback_swap`, `test_decision_blocked_digest_mismatch`, `test_decision_blocked_no_gpu_offload`;
    - `test_recommend_num_thread_prefers_unset_within_5pct`, `test_digest_normalisation`, `test_ollamalib_never_calls_pull`.
  - `test_spike_retrieval_logic.py`:
    - `test_embed_body_has_truncate_false_and_cpu_options`;
    - `test_ps_parser_detects_eviction`;
    - `test_qdrant_memory_small_roundtrip` (`pytest.importorskip("qdrant_client")`; 100 points; exact top-1).
- **Verify:**
  - `cd "$REPO" && "$PY" experiments/spikes/spike_llm_runtime.py --model qwen2.5:7b-instruct-q4_K_M --expect-digest 845dbda0ea48ed749caafd9e6037047aa19acfcfd82e704d7ca97d631a0b697e --out experiments/benchmarks/llm_runtime.json`
  - `"$PY" experiments/spikes/spike_embedder_runtime.py --model bge-m3:567m --expect-digest-prefix 790764642607 --llm-model qwen2.5:7b-instruct-q4_K_M --out experiments/benchmarks/embedder_runtime.json`
  - `"$PY" experiments/spikes/spike_qdrant_memory.py --points 2000 --dim 1024 --queries 200 --out experiments/benchmarks/qdrant_memory.json`
  - `cd "$REPO/experiments" && ../src/backend/.venv/bin/python -m pytest tests -q`
- **Done when:**
  - the three JSONs are committed and pass hygiene, each REAL-VERIFIED or BLOCKED with a reason;
  - `llm_runtime.json.decision.verdict ∈ {go, fallback, blocked}` with evaluated numbers;
  - ADR-28/29/30 are present;
  - `ollama ps` is empty at the end.
- **Wave:** 2, in parallel with 04-02/04-04 code. The measurement sessions follow D-20 (never concurrent with SPK-03 or downloads).

### 04-04 — Encoder, GDC and PDF spikes (SPK-03, SPK-04, SPK-05) → benchmark JSON + estimates ledger
- **Objective:** Measure timm offline loading, throughput and precision on the real extractor path; GDC throughput, resume and J2K/JPEG decode; and WeasyPrint VI font embedding. Close the estimates ledger.
- **Requirements:** SPK-03, SPK-04, SPK-05 (+ the SUMMARY estimate coverage from success criterion 3).
- **Files:**
  - create `experiments/spikes/{spike_timm_encoders.py, spike_gdc_download.py, spike_weasyprint_vi.py, build_estimates_ledger.py}`;
  - create `experiments/tests/{test_spike_encoder_logic.py, test_spike_gdc_logic.py, test_spike_pdf_logic.py, test_estimates_ledger.py}`;
  - outputs: `experiments/benchmarks/{timm_encoders.json, gdc_download.json, weasyprint_vi.json, estimates_ledger.json}`;
  - create `docs/phase4-report.md`;
  - update `experiments/spikes/README.md`, `AGENTS.md`/`docs/DEV_GUIDE.md` (final counts), `docs/TODO.md`.
- **Tasks:**
  1. The GDC script + logic tests.
  2. **[USER]** approve the 2-slide download (optional slide C) → `select` → `download` → `report`. Verify the MD5, the sidecars and that the JSON has no barcodes.
  3. The timm script + logic tests.
  4. **[USER]** the package install (shared with 04-03 task 7) and `fetch --accept-license cc-by-nc-4.0` (Q-C) → `run` → `timm_encoders.json`.
  5. The WeasyPrint script + tests → run → `weasyprint_vi.json`.
  6. After the 04-03 JSONs exist: the ledger, `phase4-report.md`, and recording the final test counts.
- **Tests to add:**
  - `test_spike_gdc_logic.py`:
    - `test_parse_content_range_without_bytes_prefix`, `test_parse_content_range_with_bytes_prefix`, `test_parse_content_range_rejects_garbage`;
    - `test_parse_aperio_description_j2k_mirax`, `test_parse_aperio_description_jpeg_40x`;
    - `test_read_tiff_image_description_from_bytes` (a synthetic tifffile TIFF);
    - `test_select_candidates_deterministic_order`, `test_sidecar_matches_phase6_schema`.
  - `test_spike_encoder_logic.py`:
    - `test_cosine_min_rule`;
    - `test_golden_recipe_input_is_deterministic`;
    - `test_pinned_weights_table_matches_r05`;
    - `test_fetch_refuses_nc_without_accept_license_before_network` (network callables monkeypatched to raise).
  - `test_spike_pdf_logic.py`:
    - `test_parse_pdffonts_output`, `test_only_embedded_noto_subsets_rule`, `test_nfc_probe_matching`;
    - `test_weasyprint_vi_render_smoke` (`importorskip("weasyprint")`).
  - `test_estimates_ledger.py::test_ledger_entries_resolve_or_are_deferred`. Every `evidence` pointer resolves in a committed JSON; otherwise the entry has `deferred_to` or `analytic`. It skips with a reason only before task 6.
- **Verify:**
  - `cd "$REPO" && "$PY" experiments/spikes/spike_gdc_download.py select --out data/raw/tcga_nsclc/_spike/selection.json && "$PY" experiments/spikes/spike_gdc_download.py download --selection data/raw/tcga_nsclc/_spike/selection.json --data-dir data/raw --interrupt-at-mib 64 --max-total-gib 2.5 && "$PY" experiments/spikes/spike_gdc_download.py report --selection data/raw/tcga_nsclc/_spike/selection.json --data-dir data/raw --out experiments/benchmarks/gdc_download.json`
  - `"$PY" experiments/spikes/spike_timm_encoders.py fetch --dest data/models/encoders --accept-license cc-by-nc-4.0 && "$PY" experiments/spikes/spike_timm_encoders.py run --weights-dir data/models/encoders --slide data/raw/CMU-1.svs --manifest data/processed/slide_f1b85e66658ec8c9/ext_8517d0cebf0b6e74 --out experiments/benchmarks/timm_encoders.json`
  - `"$PY" experiments/spikes/spike_weasyprint_vi.py --out experiments/benchmarks/weasyprint_vi.json && "$PY" experiments/spikes/build_estimates_ledger.py --out experiments/benchmarks/estimates_ledger.json`
  - `grep -c "TCGA-" experiments/benchmarks/*.json` → 0 for each file; `git status --short data/` → empty.
  - All five suites (commands as in 04-01).
- **Done when:**
  - the four JSONs are committed and pass hygiene;
  - both new encoders load offline with 768-d outputs (or BLOCKED is recorded);
  - both TCGA slides are MD5-verified, open in OpenSlide and have measured 40× decode rates;
  - the PDF shows only embedded Noto subsets and the VI text round-trips;
  - every SUMMARY E row is in the ledger.
- **Wave:** 2 for tasks 1–5 (in parallel with 04-02/04-03 code; GPU sessions per D-20). Task 6 runs last in the phase: it needs 04-03's JSONs, and the slide-C report needs 04-02.
</plan_breakdown>

<specifics>
## Specific Ideas
- **Paper elements de-risked, not yet reproduced:**
  - Qwen2.5-7B-Instruct as the domain-constrained LLM (PAPER §5 step 6): P10 moves it from an RTX 3080 to an RTX 3050 4 GB with partial offload.
  - Qdrant vector search (§5 step 4) becomes `:memory:` hydrated from our files (R-13).
  - The embedding model (unspecified in the paper) becomes bge-m3.
  - The frozen ConvNeXtV2 + Swin branches (§3, Fig. 1) become timm IN-22k-matched Tiny models (R-05). GAP instead of the flattened Swin map, and the 256→224 resize, follow R-24.
  - The PDF report (Fig. 9): P9 gives the title "AI Screening Support Report"; P11 adds EN/VI (D4).
- **Deviations touched:** P1 (WSI: MPP-aware patches, hence HYG-02); P9, P10 and P11 (above). Everything is recorded in ADRs, never hidden (R-24).
- **Reference values to compare against (E = planning, M = measured earlier):**
  - Qwen: decode 5–7 tok/s and prefill 200–280 tok/s (E; LocalScore Llama-3.1-8B on an RTX 3050 4 GB: 4.8 tok/s, TTFT 7.47 s); cold load 3–15 s (E); KV at 8192 = 448 MiB f16 (computed).
  - Model sizes: Qwen blob 4 683 073 952 B; bge-m3 1.2 GB.
  - bge-m3: warm CPU query 50–150 ms, cold 1–3 s (E).
  - qdrant: 2k-point hydration < 2 s (E).
  - Encoders, GPU-only (M, reference implementation): resnet 529 p/s, ConvNeXtV2-T 256, Swin-T 367, dual 140–151, peak ≤ 1.2 GiB at bs 64. Phase 3 real path: 504.8 p/s, read wait 0.26 s, RSS 2.47 GB (`perf_results/phase3_feature_extraction.json`).
  - GDC: 5–20 MB/s (E), TTFB 1.4–1.8 s (M).
  - WeasyPrint: ≤ 5 s for a 5-page report (E).

  R-15 thresholds: decode ≥ 2 tok/s and no swap.
</specifics>

<canonical_refs>
## Canonical References
**Planning (exist):**
- `.planning/research/SUMMARY.md`: R-02, R-04, R-05, R-06, R-13, R-15, R-20, R-23, R-24; Q-C, Q-E, Q-I; Key numbers.
- `.planning/ROADMAP.md` §Phase 4; `.planning/REQUIREMENTS.md` HYG/SPK; `.planning/PROJECT.md` §Constraints.
- `.planning/research/PAPER.md` §5 (pipeline), §8 (P1, P9–P11).

**Research:**
- `.planning/research/CODEBASE-INTEGRATION.md`: §0 F12/F13; §2.4 (encoder table, redirect UNVERIFIED); §4.3; §5 (backward-compatibility risks); §6.
- `.planning/research/DATASET.md`: §4.1 (header sample, J2K case), §4.2 (MPP blocker), §4.3, §5.1 (GDC endpoint behaviour), §5.3–5.4.
- `.planning/research/GENERATION-SAFETY.md`: §2.1–2.7, §3, §13, §14 "Phase LLM-0".
- `.planning/research/RETRIEVAL.md`: §3.1–3.2, §4.1–4.3, §10.4, §12 (S1–S3).
- `.planning/research/VISION.md`: §2.1, §2.3, §2.5, §3, §7.
- `.planning/research/REPORT-UI.md`: §1 F12, §6.1–6.3, §11.
- `.planning/codebase/{STACK,TESTING,CONCERNS}.md`.

**Neighbour contracts (exist):**
- `.planning/phases/06-tcga-nsclc-cohort-acquisition-qc/06-CONTEXT.md` D-32..D-34, D-40 (layout, sidecar, Content-Range regex, `mpp_tolerance`, `X_QC_GRID_CAP`).
- `…/07-baseline-mil-on-real-data-first-real-checkpoint/07-CONTEXT.md` D-05 (the `--mpp-tolerance` flag is theirs).
- `…/08-dual-path-encoders-cohort-features/08-CONTEXT.md` D-09, D-12..D-17 (weights layout, accept, golden, fp16 rule).
- `…/13-grounded-generation-safety-engine/13-CONTEXT.md` D-06 (`LLMSpec`), RunnerOptions, the `num_thread` default.
- `…/14-assistant-service-integration/14-CONTEXT.md` D-39 (ADR-25 reserved).
- `…/15-ai-insight-follow-up-q-a-pdf-report-ui/15-CONTEXT.md` D-49/D-50 (fonts, `data:`-only fetcher).
- `…/17-rag-safety-systems-evaluation/17-CONTEXT.md` (estimates → measurements).

**Repo docs:**
- `docs/DECISIONS.md` ADR-15, ADR-16, ADR-17, ADR-18, ADR-19, ADR-24; `docs/DEV_GUIDE.md`; `docs/TODO.md:85`; `docs/ARCHITECTURE.md` §On-disk artifacts; `AGENTS.md`; `experiments/README.md`; `docs/s44163-026-01492-w.pdf`.

**Code:** `.gitignore`; `src/ai/wsi_ai/imaging/{patch_extraction,patch_sampling,patch_manifest}.py`; `src/backend/app/{api/routes/patches.py, api/routes/slides.py, services/patch_service.py, schemas/tissue.py, schemas/slides.py, schemas/analysis.py, errors.py}`; `src/ai/wsi_ai/features/{encoder,encoder_specs,extractor,weights,patch_dataset}.py`; `experiments/prepare_features.py`; `experiments/benchmarks/benchmark_feature_extraction.py`; `perf_results/phase3_feature_extraction.json` (git-ignored, local).

**Created by this phase:** `experiments/spikes/*`, `experiments/benchmarks/{llm_runtime,embedder_runtime,qdrant_memory,timm_encoders,gdc_download,weasyprint_vi,estimates_ledger}.json`, ADR-26..30, `docs/phase4-report.md`.
</canonical_refs>

<code_context>
## Existing Code Insights
### Reusable Assets
- `atomic_publish_dir` (`patch_manifest.py:149-157`): the spike JSON and weights writes use the same tmp + `os.replace` idea.
- `benchmark_feature_extraction.py`: `read_throughput` (`:44-53`) and `encode_throughput` (`:56-88`) patterns; the report header (`:107-118`); `software_versions()` (`extractor.py:250`).
- `Encoder(spec, module, device, weights_sha256)` (`encoder.py:64-81`) accepts any `nn.Module` and spec, so SPK-03 can use `extract_features` (`extractor.py:105-115`) without touching `src/`.
- `encoder_weights_path` (`encoder_specs.py:125-126`) gives `<dir>/<encoder_id>/<file>`. The weights CLI downloads with `torch.hub.download_url_to_file(..., hash_prefix=...)` (`weights.py:42-44`).
- `prepare_manifest` (`experiments/prepare_features.py:53-83`) is the one manifest builder for batch work; SPK-04 reuses it. `read_thumbnail` (`tissue_detection.py:287`), `detect_tissue` (`:122`), `compute_mask_id` (`:321`) and `compute_slide_id` (`slide_identity.py:23`).
- Backend test fixtures: `settings.processed_dir` is isolated (`tests/conftest.py:65-70`); `make_pyramidal_tiff` (`:22`).

### Established Patterns
- Identity by hashing a config string or dict. Adding serialized content changes IDs, so new data is serialized only when non-default (R-06; here, D-08).
- Real-data tests skip with a reason when artifacts are absent (`test_phase2_real_svs.py:15-24`). `real_client` writes into the real `data/processed` (`:34-38`), so it re-publishes the CMU-1 manifest on every run. The fingerprint must therefore stay the same.
- The API process never imports torch (`test_analysis_api.py:178-196`).
- Errors are `WsiError` subclasses with a stable `code` and `status_code` (`errors.py:23-76`); `ExtractionConfigError` is 422 (`:74-76`).
- The registry walks `data/raw` recursively and sorts by `display_name.lower()` (`slide_registry.py:76-91`), so TCGA slides ("TCGA-…") sort after "CMU-1.svs" and `slides[0]` in the real tests stays CMU-1 (VERIFIED).

### Integration Points (verified by reading)
- `.gitignore:17-18` (`lib/`, `lib64/`), `:224-232` (data rules), `:254-255` (`perf_results/`, `*.perf.json`). `git check-ignore` today does not ignore `data/knowledge|indexes|assistant|audit|staging/…`, but does ignore `src/frontend/src/lib/x.ts` via `:17`.
- `patch_extraction.py`:
  - `:50-98` config and `cache_key`; `:81-82` `max_patch_count`, which is used by nothing but `cache_key`/manifest;
  - `:101-124` `PatchRecord` (`actual_mpp_*` at `:123-124`);
  - `:153-197` `_footprint_target_mpp`; `:219-257` `select_native_level`, which raises at `:250-255`.
- `patch_sampling.py`: `:32-43` (`max_grid_patches=200_000` at `:42`); `:46-64` `PatchGridResult`; `:103-113`; `:147-150`; `:191-226` (silent return at `:221-222`).
- `patch_manifest.py`: `:63-71` (ID), `:115-140` (manifest dict), `:160-173` (`_config_to_dict`), `:232-252` (fingerprint and `geometry_config`), `:255-270` (`read_config`), `:295-298`, `:370-383`.
- `patch_service.py`: `:97-109` (grid, `ValueError` → 422), `:112` (ID computed after the grid), `:145-146`, `:261-275`, `:306-316` (`_get_mpp`, the monkeypatch point).
- `experiments/prepare_features.py:70`: the ID is computed **before** the grid; manifest reuse at `:72-77`.
- `routes/patches.py:26`, `:86` (`output_dir`); `routes/slides.py:25` and `schemas/slides.py:28` (`data_dir`); `api.ts:32`, `:182`; `schemas/tissue.py:90-91`.
- `test_patch_api.py:194` and `test_phase2_real_svs.py:179,184` read `output_dir`. `test_patch_extraction.py:275-285` asserts truncation to ≤ 10.
- **On-disk facts:**
  - CMU-1 manifest `ext_8517d0cebf0b6e74`: native L0, mtf 0.1, `mc` 5000, `mask_bca7cc324f46078c`, 22 912 candidates, 4 524 accepted, format 1.1, fingerprint `a66ef456…33da`, referenced by `feat_4f087f39734f8c14`.
  - The synthetic manifest `slide_5ba9d48a1b38abdf/ext_71127863600863c3` (256 patches).
- **Environment (read-only probes during gathering):**
  - Ollama 0.32.4 is up with no model loaded. Only Selene and qwen3:30b are pulled (no qwen2.5, no bge-m3). The unit environment shows no `OLLAMA_*` overrides.
  - GPU 583/4096 MiB used; MemAvailable 5.46 GiB.
  - timm, qdrant_client, weasyprint, safetensors and huggingface_hub are not installed. httpx 0.28.1, jinja2 3.1.6, torch 2.14.0+cu130, tifffile and scipy 1.18.1 are installed.
  - `pdffonts`/`pdftotext` and the system Noto fonts are present.
  - OpenSlide generic-tiff reports `openslide.mpp-x = None` for TIFF resolution tags.
</code_context>

<risks>
## Risks
| Risk | Impact | Mitigation | How detected |
|---|---|---|---|
| Qwen2.5-7B decodes < 2 tok/s or swaps with ~4.5 GiB free | Insight/Q&A UX; R-15 fallback | D-26 rule; fallback order q4_K_S → 1.5B; Q-I only with approval | `llm_runtime.json.decision` |
| Pulled digest ≠ research pin, or `/api/tags` digest semantics differ | Wrong pin in Phase 13 `LLMSpec` | Record both; BLOCKED on mismatch; ADR-29 pins the measured digest | Preflight `digest_match` |
| Measurements contaminated (desktop GPU use, downloads, other models) | Misleading numbers | D-20 preflight thresholds, serial sessions, conditions recorded | `conditions`, `notes` |
| `pip install` upgrades torch/numpy/pydantic | Breaks the CUDA stack or tests | Dry-run review first; exact pins; abort if torch changes | Dry-run output; `software` block |
| timm 1.0.30 incompatible with torch 2.14; `reset_classifier` semantics differ | Phase 8 blocked | SPK-03 smoke + head-equivalence check; BLOCKED recorded | `timm_encoders.json` |
| HF 302 not followed by `torch.hub` | Weights CLI download fails | urllib fallback in the spike; result feeds Phase 8 D-16 | `download_method` |
| Tolerance serialization changes CMU-1 `ext_`/fingerprint/`feat_` | Every cache and checkpoint orphaned | D-08 conditional serialization; goldens written test-first; real CMU-1 test | Golden and real tests |
| The accepted-count cap breaks an existing flow | 422 where it used to succeed | Semantics chosen so that CMU-1 (4 524 ≤ 5 000) and the UI default (100k) pass; clear error code | Backend tests, the real test |
| Candidate cap now raises (200k) instead of truncating | Huge ROIs fail loudly | Intended; message suggests an ROI or a higher cap; the TCGA sample max is ≈68k | `test_candidate_cap_raises` |
| Backend and batch compute different `ext_` under tolerance | Duplicate manifests, cache misses | D-13 shared resolver; consistency test | `test_prepare_manifest_id_consistent_under_tolerance` |
| Spike slides in `data/raw` change which slide the real tests use | Real tests hit a TCGA slide | Registry sort keeps CMU-1 first; spike manifests go to temp dirs | Real tests stay green |
| A committed JSON leaks paths, barcodes or the hostname | Rule violation | `sanitize()` at write time + a global hygiene test | `test_benchmark_json_hygiene.py` |
| No J2K candidate found, or GDC throttling/variance | SPK-04 incomplete | Known J2K case first; bounded probes; BLOCKED with a reason; resume logic | `gdc_download.json` |
| WeasyPrint 70 fetcher API differs; glyph fallback to a non-Noto font | Phase 15 D-50 rework | Spike records `fetcher_api`; `pdffonts` rule | `weasyprint_vi.json` |
| The spike unloads the user's own Ollama models | User surprise | Warn plus a note; approval listed | `notes` |
</risks>

<user_actions>
## User Actions & Approvals
1. **Installs (blocks SPK-02 qdrant, SPK-03, SPK-05):** `cd "$REPO/src/backend" && .venv/bin/pip install --dry-run -r ../../experiments/spikes/requirements-spikes.txt`, review the output, then run it without `--dry-run`. This installs timm 1.0.30 (+ huggingface_hub, safetensors), qdrant-client 1.19.1 (+ grpcio, protobuf, portalocker, h2) and weasyprint 70.0 (+ pydyf, cffi, tinycss2, …) into the shared venv.
2. **Ollama pulls (≈5.9 GB; blocks SPK-01/02):** `ollama pull qwen2.5:7b-instruct-q4_K_M` (4.68 GB) and `ollama pull bge-m3:567m` (1.2 GB). They land in Ollama's own store outside `data/` (Q-E default: yes, ADR-28). On FALLBACK, a second approved pull of the chosen tag is needed.
3. **Encoder weights (≈229 MB; blocks the offline-load part of SPK-03):** run `fetch --accept-license cc-by-nc-4.0`. This types the Q-C non-commercial confirmation (default assumed: course project). If declined, ConvNeXtV2 is measured with random init for throughput only, and its load is marked BLOCKED.
4. **TCGA downloads (≈1–2 GB; blocks SPK-04):** 2 slides (A J2K, B Aperio-JPEG 40×). **Optional slide C** (20×, MPP 0.500–0.530, ≈0.2–1 GB) upgrades the HYG-02 tolerance path to R. Default: not downloaded.
5. **Measurement windows:** close GPU/RAM-heavy apps; do not use other Ollama models or run downloads during SPK-01/02/03. Approve that the spike may unload models already loaded in Ollama.
6. **Q-I** (`OLLAMA_KV_CACHE_TYPE=q8_0`, a systemd edit that needs sudo): default **no**. It is asked only if SPK-01 fails on swap alone.
7. Nothing blocks HYG-01..03.
</user_actions>

<exit_checklist>
## Exit Checklist
- **HYG-01 (I,S):**
  - `test_repo_hygiene.py` is green (all parametrized cases);
  - `git ls-files data/` → `data/raw/README.txt`;
  - `test_benchmark_json_hygiene.py` is green.
- **HYG-02 (I,S,R):**
  - `TestMppTolerance`, `TestExtractionIdentityRegression`, `TestPatchLimits` and the manifest tests are green;
  - the backend tolerance/limit tests are green;
  - **R:** `test_cmu1_extraction_id_and_fingerprint_unchanged` PASSED (not skipped): `ext_8517d0cebf0b6e74`, fingerprint `a66ef456…33da`;
  - optional R: `gdc_download.json` slide C has `mpp_tolerance_applied: true`.
- **HYG-03 (I,S):**
  - `test_extract_response_has_only_ids_and_counts`, `test_no_filesystem_paths_in_phase2_json_responses` and `test_health` (no `data_dir`) are green;
  - `docs/TODO.md:85` is ticked.
- **SPK-01 (R):** `experiments/benchmarks/llm_runtime.json` has:
  - digest match, TTFT, prefill/decode tok/s, and `size_vram`/`gpu_fraction` at 4096 and 8192;
  - Ollama RSS, JSON and enum validity, streaming + format, 3-run hashes and unload/VRAM recovery;
  - `decision`.
  - ADR-29 is present.
- **SPK-02 (R):**
  - `embedder_runtime.json`: cold/warm CPU latency, `num_gpu0_honoured`, `qwen_evicted`, batched-vs-single and CPU-vs-GPU cosine;
  - `qdrant_memory.json`: 2k × 1024 hydration and `query_points` p50/p95;
  - ADR-30 is present.
- **SPK-03 (R):** `timm_encoders.json` has `offline_load_ok`, `[B,768]` for both encoders, real-path p/s, read-wait and peak VRAM, and fp16/bf16 cosine min over 256 CMU-1 rows.
- **SPK-04 (R):** `gdc_download.json` has ≥ 2 slides (one J2K) with MB/s, a 206 resume with offset ok, `md5_ok`, OpenSlide open ok and the 40× decode rates.
- **SPK-05 (R):** `weasyprint_vi.json` has `only_embedded_noto_subsets: true`, `vi_roundtrip_ok: true`, `torch_imported_in_child: false` and render times.
- **Estimates:** `estimates_ledger.json` covers every SUMMARY E row, and `test_ledger_entries_resolve_or_are_deferred` is green.
- **Suites green:**
  - wsi_ai ≥ 232 (207 + ≈25);
  - backend ≥ 118 (88 + ≈30 incl. parametrized);
  - experiments ≥ 40 (4 + ≈36);
  - vitest 16; Playwright 1; `tsc` and `vite build` clean.

  Exact counts are recorded in `AGENTS.md` and `docs/DEV_GUIDE.md`.
- **Docs updated:** DECISIONS, TODO, DEV_GUIDE, AGENTS, `experiments/README.md`, ARCHITECTURE §On-disk, `docs/phase4-report.md` (VI).
- **ADRs:** ADR-26, 27, 28, 29, 30 (ADR-25 untouched, reserved for Phase 14).
- **Final state:** `ollama ps` is empty; no tracked file under `data/` except the README.
</exit_checklist>

<deferred>
## Deferred Ideas
- These go to Phase 5 (RUN-01): a production GPU lease, the Ollama-unload helper and the `gpu_busy` checks. Phase 14 adds the lanes and cooperative yield.
- The `--mpp-tolerance` CLI flag and the batch pilot (patches/slide over 10 slides) go to Phase 7.
- These go to Phase 8: the ConvNeXtV2/Swin specs, the timm builder, `preprocess_uint8_batch`, `LICENSE_ACCEPTED.json`, the committed golden file, 30-minute thermal runs and the TCGA 40× encoder benchmarks.
- The concurrent-download aggregate throughput (2–4 streams) goes to the Phase 6 `--limit 2` pilot.
- The bge-m3 vs qwen3-embedding A/B and the real-corpus index build go to Phases 11/17.
- The vendored fonts, the production fetcher and the real report render budget go to Phase 15.
- The full import guard (transformers, sentence_transformers, new endpoints) goes to Phase 14 (SVC-06).
- `.venv-eval` ignore coverage and the systems benchmarks P1–P9 go to Phase 17.
- The manifest-backed patch thumbnail endpoint (in-memory `_find_patch`) goes to Phase 10.
- Anchoring other broad PyPA rules (`build/`, `env/`, `downloads/`) goes to v2/backlog, only if the forward-path test flags a collision.
</deferred>

---
*Phase: 04-feasibility-spikes-repo-hygiene*
*Context gathered: 2026-09-28*
