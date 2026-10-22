# Phase 4: Feasibility spikes & repo hygiene - Research

**Researched:** 2026-09-29
**Domain:** Repo hygiene (git-ignore correctness), MPP-tolerant patch extraction, and five
feasibility spikes (local LLM runtime, embedder+vector search, timm encoders, GDC download,
WeasyPrint PDF) — measurement-only, no product code beyond the two hygiene fixes.
**Confidence:** HIGH for code-anchor accuracy and repo-hygiene mechanics (independently
re-verified this session); MEDIUM-HIGH for third-party API surfaces (official docs/PyPI JSON API
checked this session); LOW/UNVERIFIED for anything that requires a live model load, a GDC network
call, or an actual `pip install` — all forbidden in this research session by the orchestrator's
read-only constraint and correctly deferred to plan execution.

<user_constraints>
## User Constraints (from CONTEXT.md)

04-CONTEXT.md (776 lines) is the canonical, locked source for this phase. It is unusually
complete: it already contains locked decisions D-01..D-41 (sections A-K), verified line numbers,
pinned versions/digests, the full test list per plan, and verify commands. **This research does
not re-open or re-litigate any of them.** Per the orchestrator's explicit instruction, the Locked
Decisions below are summarized by ID with a one-line pointer rather than reproduced in full (the
full text — including exact code blocks, golden values, and per-field rationale — is canonical only
in 04-CONTEXT.md `<decisions>` and must be read there by the planner, not re-derived from this
summary). "Claude's Discretion" and "Deferred Ideas" are reproduced verbatim below since they are
compact and load-bearing for scoping.

### Locked Decisions (summary; full text is canonical in 04-CONTEXT.md `<decisions>`)

**A. Repository data boundary (HYG-01):** D-01 rewrites `.gitignore:224-231` to `/data/*` +
`!/data/raw/` + `/data/raw/*` + `!/data/raw/README.txt` (kept: `:232-234`, `:253-255`). D-02 anchors
`lib/`→`/lib/`, `lib64/`→`/lib64/` at `:17-18`. D-03 adds `test_repo_hygiene.py` using
`git check-ignore --no-index -q` (exit 0/1), skipped if git/worktree missing. D-04 defines the
benchmark-JSON hygiene policy (no paths/TCGA barcodes/GDC UUIDs/URLs/hostnames; allowed: role
labels, `data_release`, sha256 digests, model tags, opaque `slide_/ext_/feat_` IDs, endpoint names,
`experiments/benchmarks/<file>.json#/<pointer>` evidence refs), enforced by `spikelib.sanitize()` +
`test_benchmark_json_hygiene.py` on every `experiments/benchmarks/*.json` (present and future).

**B. MPP tolerance and explicit limits (HYG-02):** D-05 adds `mpp_tolerance: float =
DEFAULT_MPP_TOLERANCE` (0.05, max 0.10) appended after `allow_upsampling` in
`PatchExtractionConfig`, with `__post_init__` validation. D-06 is the target-mpp-only tolerance
algorithm (native_level ignores it): accepts `slide_mpp ≤ target/(1-tol)` (0.5263 at default
tolerance), clamps the footprint to a level-0 read at the output size when in-tolerance, raises the
new `MppOutOfToleranceError` (a `ValueError` subclass, message keeps "finer") otherwise. D-07 adds
`FootprintResolution`/`resolve_level0_footprint`, preserving `compute_level0_footprint`'s 4-tuple
signature as a wrapper. D-08 is the identity rule: the tolerance enters `cache_key()`/
`compute_extraction_id()`/`_config_to_dict()` **only when it changed the geometry** — golden values
pinned: CMU-1 → `ext_8517d0cebf0b6e74` (native), `ext_71d11269347b7894` (target mode, not applied),
fingerprint `a66ef456…33da`; synthetic → `ext_71127863600863c3`. D-09 adds tolerance/effective-MPP
fields to `PatchGridResult`. D-10 adds a non-fingerprinted `resolution` block to the manifest. D-11
replaces silent truncation with `PatchCountLimitError` for both `max_grid_patches` (candidate cap,
200k) and `max_patch_count` (accepted cap, default 100k; CMU-1 real value 4524≤5000). D-12 wires the
backend (`PatchExtractionParams.mpp_tolerance`, new `PatchCountLimitExceededError` 422). D-13 makes
`prepare_features.py`'s batch ID computation tolerance-aware, matching the backend.

**C. No paths in API responses (HYG-03):** D-14 removes `output_dir` from
`PatchExtractionResponse` (backend + TS). D-15 removes `data_dir` from `HealthResponse` (backend +
TS). D-16 switches tests to read via `settings.processed_dir / slide_id / extraction_id`.

**D. Spike framework (all SPK):** D-17 lays out `experiments/spikes/` (never imported by `src/`),
with `spikelib.py` providing torch-free path helpers (`repo_root()`, `raw_dir()`, `processed_dir()`,
`encoder_weights_dir()`, `spike_local_dir()`, `benchmarks_dir()`) resolved from `Path(__file__)`,
never CWD; `--out` confined to `benchmarks_dir()`, local artifacts confined to `data/`/`WSI_*`.
D-18 defines the `spike-result/1.0` JSON envelope (schema, spike_id, honesty_level, git/host/
software snapshots, conditions, results, decision, unverified, notes) and the `spikelib` API
(`host_snapshot`, `git_info`, `gpu_used_mib`, `meminfo`, `ResourceSampler`, `percentiles`,
`cosine_stats`, `sanitize`, `make_envelope`, `write_result`). D-19 pins `timm==1.0.30`,
`qdrant-client==1.19.1`, `weasyprint==70.0` behind a dry-run review + `constraints-spikes.txt`
pinning the four installed versions (torch 2.14.0+cu130, torchvision 0.29.0+cu130, numpy 2.5.3,
pydantic 2.13.5); `src/ai/pyproject.toml` is **not** edited this phase. D-20 is the measurement
hygiene order (SPK-01 → SPK-02 embedder → unload → SPK-03 → SPK-04/05 CPU+network, never
overlapping; preflight refuses below 1024 MiB non-Ollama GPU use or <3.5 GiB MemAvailable). D-21
marks synthetic fixtures explicitly.

**E-I. SPK-01..05 specifics:** exact CLI flags, request bodies, metrics, and go/fallback decision
rules for the LLM (D-22..D-27, R-15 thresholds: decode ≥2 tok/s, no swap; fallback order
q4_K_S → 1.5B, never Qwen2.5-3B), embedder+qdrant (D-28..D-30), timm encoders (D-31..D-33, pinned
weights table with revisions/sha256/licences), GDC download (D-34..D-36, role labels A/B/[C]), and
WeasyPrint (D-37) are all defined in full in 04-CONTEXT.md sections E-I and are **not** reproduced
here; this research's "Resolved Unknowns" section above adds corrections/clarifications to several
of these (WeasyPrint fetcher API, qdrant `create_collection` shape) without altering their intent.

**J. Estimates ledger (D-38)** and **K. ADRs and docs (D-39..D-41)**: ADR-26/27 land Accepted;
ADR-28..31 land as drafts (`Proposed (draft)`) pending user acceptance at phase verification — a
FALLBACK verdict in ADR-29 changes locked project decision D2 and requires explicit user
acceptance, never silent adoption. D-41 extends `test_api_process_does_not_import_torch` to also
assert `timm`/`qdrant_client`/`weasyprint` stay out of `sys.modules` in the API process.

### Claude's Discretion (verbatim from 04-CONTEXT.md)
- Exact message wording and the `required` computation in `PatchCountLimitError` (an analytic count or "> limit").
- The contents of the synthetic prompt and embedding fixtures (≈2.5k-token EN prompt, 8 evidence items, VI variant). JSON key names inside `results` beyond those listed above.
- Whether `ProcessingPanel` shows an "MPP tolerance applied (0.5023 µm/px)" note; this is optional and must not change vitest counts.
- Sampler interval; number of warm repetitions beyond the minimums; extra optional SPK-01 probes (special-token literals, cancel-on-disconnect).
- The `docs/phase4-report.md` structure; the order of ADR paragraphs.

### Deferred Ideas (OUT OF SCOPE; verbatim from 04-CONTEXT.md `<deferred>`)
- These go to Phase 5 (RUN-01): a production GPU lease, the Ollama-unload helper and the `gpu_busy` checks. Phase 14 adds the lanes and cooperative yield.
- Phase 5 (R-25) adds `wsi_ai/runtime/paths.py`; spikelib's path helpers then delegate to it. Phase 6 (R-28) adds `wsi_ai/privacy.py`; `spikelib.sanitize()` and `test_benchmark_json_hygiene.py` then switch to `scan_public_payload` (same patterns, D-04).
- The TCGA display-name redaction in the slide API goes to Phase 6 (D-49/D-50).
- The `--mpp-tolerance` CLI flag and the batch pilot (patches/slide over 10 slides) go to Phase 7.
- These go to Phase 8: the ConvNeXtV2/Swin specs, the timm builder, `preprocess_uint8_batch`, `LICENSE_ACCEPTED.json`, the committed golden file, 30-minute thermal runs and the TCGA 40× encoder benchmarks.
- The concurrent-download aggregate throughput (2–4 streams) goes to the Phase 6 `--limit 2` pilot.
- The bge-m3 vs qwen3-embedding A/B and the real-corpus index build go to Phases 11/17.
- The vendored fonts, the production fetcher and the real report render budget go to Phase 15.
- The full import guard (transformers, sentence_transformers, new endpoints) goes to Phase 14 (SVC-06).
- `.venv-eval` ignore coverage and the systems benchmarks P1–P9 go to Phase 17.
- The manifest-backed patch thumbnail endpoint (in-memory `_find_patch`) goes to Phase 10.
- Anchoring other broad PyPA rules (`build/`, `env/`, `downloads/`) goes to v2/backlog, only if the forward-path test flags a collision.
</user_constraints>

## Summary

04-CONTEXT.md for this phase is unusually complete (776 lines, line-level code citations, pinned
hashes/versions, per-plan test lists and verify commands). This research does **not** re-open any
locked decision (D-01..D-41). Its value is four-fold, matching the orchestrator's priority order:

1. A **Validation Architecture** section (mandatory for this project's `nyquist_validation: true`
   config) mapping every HYG/SPK requirement to a concrete, automatable check, and stating plainly
   which parts of SPK-01..05 are pytest-automatable (the pure logic/decision functions, the JSON
   hygiene scan) versus human-run measurement scripts (the live Ollama/GDC/WeasyPrint calls).
2. **Resolution of every item 04-CONTEXT.md marks UNVERIFIED**, using official docs, the PyPI JSON
   API, and local read-only probes (Ollama, journalctl, systemctl, pytest --collect-only). Two
   corrections/clarifications of substance were found: the WeasyPrint 70 fetcher API has a cleaner
   idiom than CONTEXT's draft, and the "biggest install risk" (timm/qdrant-client/weasyprint vs.
   the pinned torch/numpy/pydantic stack) resolves to **no declared conflict** per each package's
   own `Requires-Dist`.
3. A **code-anchor drift check**: every file:line citation in 04-CONTEXT.md's `<code_context>` and
   `<decisions>` sections that this research was asked to spot-check was read this session and
   found byte-accurate against the current working tree (2026-09-29, branch
   `planning/v1-clinicgraphrag`, clean tree). **No drift found.** This is reported as a table below
   because the orchestrator asked for one, not because a problem was found.
4. **Planning pitfalls** not already covered in 04-CONTEXT.md's own risk table — the most
   consequential one is a concrete sequencing hazard in plan 04-02 (Task 3-7 pytest runs can
   silently overwrite the real CMU-1 manifest *before* the Task 8 fingerprint gate fires).

**Primary recommendation:** Proceed with 04-CONTEXT.md's plan breakdown unchanged (04-01 → 04-02 →
04-03 → 04-04, strictly serial). Add to 04-02: run only targeted test files during Tasks 3-7
(never the unfiltered `pytest -q` on `src/backend`, which silently re-publishes the real CMU-1
manifest via `test_persistent_extraction`) and defer any full-suite run to *after* Task 8's
fingerprint check passes. Adopt WeasyPrint's `URLFetcher(allowed_protocols=['data'])` (CourtBouillon
docs, v70) instead of a hand-rolled fetcher function for SPK-05.

## Phase Requirements

| ID | Description | Research Support |
|----|-------------|------------------|
| HYG-01 | `data/*` git-ignored except README; `git ls-files data/` test | Code-anchor check confirms `.gitignore:17-18,224-234,253-255` match CONTEXT's cited "current" text exactly; scratch-repo repro (below) independently reproduces the D-01/D-03 bug-and-fix mechanics claimed in CONTEXT |
| HYG-02 | `target_mpp` MPP tolerance (default 0.05), explicit patch-count limits, unchanged IDs | Code-anchor check confirms every cited line in `patch_extraction.py`, `patch_sampling.py`, `patch_manifest.py`, `patch_service.py`, `prepare_features.py` matches current code exactly; Validation Architecture section below flags the `test_persistent_extraction` sequencing hazard for 04-02 |
| HYG-03 | No filesystem path in API JSON responses | Code-anchor check confirms `routes/patches.py:26,86`, `routes/slides.py:25`, `schemas/slides.py:28`, `api.ts:32,182` all currently leak the cited fields exactly as described |
| SPK-01 | Qwen2.5-7B-Instruct Q4_K_M runtime measurement | Ollama `/api/chat`, `/api/ps`, `/api/generate` (unload), `/api/show` fields resolved via official docs + local read-only probes (`/api/ps` empty, `/api/show` has no `digest` key, `systemctl show ollama -p Environment` clean, `journalctl -u ollama` readable without sudo) |
| SPK-02 | bge-m3 embedder + qdrant `:memory:` measurement | `/api/embed` truncate/num_gpu fields resolved (official docs + a live GitHub issue on `truncate:false` behaviour); qdrant-client 1.19.1 `location=":memory:"`, `create_collection`, `query_points` signatures resolved via source; confirmed `import qdrant_client` does not import torch |
| SPK-03 | timm ConvNeXtV2-T / Swin-T offline load + throughput + precision | `pretrained_cfg_overlay`, `reset_classifier(0)`, ConvNeXtV2 `forward_head(pre_logits=True)`, Swin `forward_features` NHWC layout all resolved via official timm docs/source; `encoder_specs.py`/`encoder.py`/`extractor.py` anchors re-verified; `torch.hub.download_url_to_file` redirect behaviour confirmed genuinely unresolved (see Open Questions) |
| SPK-04 | GDC download throughput, Range-resume, OpenSlide decode | GDC Range/206/Content-MD5/HEAD-400 facts already empirically measured in this project's own `DATASET.md` (2026-09-28); this session could not re-verify live (network access to GDC is forbidden by the research scope) but found no contradiction |
| SPK-05 | WeasyPrint 70 VI PDF, embedded-only fonts | Official CourtBouillon v70 docs resolve the fetcher API precisely (`URLFetcher` class, `allowed_protocols`); local probe confirms Pango 1.52.1 ≥ required 1.44.0 and the three Noto font sha256 prefixes match CONTEXT exactly |

## Architectural Responsibility Map

| Capability | Primary Tier | Secondary Tier | Rationale |
|------------|-------------|----------------|-----------|
| `.gitignore` / repo hygiene | Repo config (no runtime tier) | — | Build-time artifact, not served by any process |
| MPP tolerance + patch limits | AI/Algorithm (`wsi_ai`, torch-free imaging module) | API/Backend (`patch_service.py` passthrough) | Geometry math belongs with the extraction algorithm; the backend only maps `ValueError` subclasses to HTTP codes |
| No-paths-in-responses (HYG-03) | API/Backend (Pydantic schemas) | Frontend (TS types, optional-field removal) | Response shape is a backend contract; the frontend never read the removed fields |
| SPK-01 LLM runtime measurement | External system runtime (Ollama, out-of-process) | Experiments/CLI (`spike_llm_runtime.py`) | Ollama is a system service outside the FastAPI/worker process tree (ADR-28); the spike is a client script, never imported by `src/` |
| SPK-02 embedder + qdrant `:memory:` | External system runtime (Ollama) + Experiments/CLI | — | Same as above; qdrant runs in-process **inside the spike script only**, never inside the API |
| SPK-03 timm encoders | Experiments/CLI (spike-local `EncoderSpec`) | AI/Algorithm (reuses `Encoder`/`extract_features` from `wsi_ai.features`) | The spike exercises the real extractor path without registering anything in `src/`; registration is Phase 8 |
| SPK-04 GDC download | Experiments/CLI + external network (GDC API) | Storage (`data/raw`, `data/spikes/gdc/`, git-ignored) | Network client + storage; no backend/frontend involvement |
| SPK-05 WeasyPrint PDF | Experiments/CLI (torch-free subprocess) | — | Standalone renderer process; Phase 15 owns the production `report_pdf` worker job |

## Code-Anchor Drift Check (2026-09-29, branch `planning/v1-clinicgraphrag`, clean tree)

Every file:line citation below was opened with `Read` this session and compared verbatim against
04-CONTEXT.md's claim. Result: **no drift in any of the following.**

| Cited anchor | CONTEXT claim | Verified content (this session) | Status |
|---|---|---|---|
| `.gitignore:17-18` | `lib/`→`/lib/`, `lib64/`→`/lib64/` are the **current** (pre-fix) lines | Line 17 `lib/`, line 18 `lib64/` | Matches — unfixed as described |
| `.gitignore:224-231` | comment + `data/raw/*`..`data/jobs/` block to be replaced | Lines 224-231 exactly: `# Real WSI datasets...` through `data/jobs/` | Matches |
| `.gitignore:232-234` | `experiments/runs/`, `*.tiles/`, `.dzi_cache/` kept | Lines 232-234 exactly | Matches |
| `.gitignore:253-255` | `perf_results/`, `*.perf.json` kept | Lines 254-255 (254 comment at 253) | Matches |
| `patch_extraction.py:50-98` | `PatchExtractionConfig` + `cache_key()` | Class at 50-98, `cache_key` at 87-98 | Matches |
| `patch_extraction.py:81-82` | `max_patch_count` docstring "total candidate patches" (to be corrected to "accepted") | Line 81-82 exactly: `max_patch_count: int = 100_000` / `"""Safety limit on total candidate patches."""` | Matches — confirms D-11's correction is needed |
| `patch_extraction.py:101-124`, `:123-124` | `PatchRecord`, `actual_mpp_x/y` | Class 101-124; `actual_mpp_x`/`actual_mpp_y` at 123/124 | Matches |
| `patch_extraction.py:153-197` | `_footprint_target_mpp` | Function spans 153-197 | Matches |
| `patch_extraction.py:219-257`, raise at `:250-255` | `select_native_level` | Function 219-257; `ValueError` raised at 251-255 (condition at 250) | Matches |
| `patch_sampling.py:32-43`, `max_grid_patches=200_000` at `:42` | `PatchGridConfig` | Lines 32-43; `max_grid_patches: int = 200_000` at line 42 | Matches exactly |
| `patch_sampling.py:46-64` | `PatchGridResult` | Lines 46-64 | Matches |
| `patch_sampling.py:147-150` | `actual_mpp_x/y` assignment in `PatchRecord(...)` | Lines 149-150: `actual_mpp_x=slide_mpp_x, actual_mpp_y=slide_mpp_y,` | Matches exactly |
| `patch_sampling.py:191-226`, silent return at `:221-222` | `_grid_positions` truncation | Function at 191-226; `if len(positions) >= max_patches: return positions` at 221-222 | Matches exactly |
| `patch_manifest.py:63-71` | `compute_extraction_id` | Lines 63-71 | Matches |
| `patch_manifest.py:77-88` | `write_patch_manifest(...)` signature | Lines 77-88 (def + params) | Matches |
| `patch_manifest.py:160-173` | `_config_to_dict` (11-key dict) | Lines 160-173, 11 keys | Matches — confirms D-08's "existing 11-key dict" baseline |
| `patch_manifest.py:224-252` | `fingerprint` + `geometry_config` | 224-239 (fingerprint), 241-252 (geometry_config) | Matches |
| `patch_manifest.py:255-270` | `read_config` | Lines 255-270 | Matches |
| `patch_manifest.py:295-298` | `_REQUIRED_KEYS` (8 keys, no `resolution`) | Lines 295-298, exactly 8 keys | Matches — confirms D-10's "not in `_REQUIRED_KEYS`" claim |
| `patch_manifest.py:373-387` | `manifest_summary` | Lines 373-387 | Matches |
| `patch_service.py:97-109` | grid generation, `ValueError`→`ExtractionConfigError` | Lines 98-109 (try/except) | Matches |
| `patch_service.py:112` | `extraction_id` computed **after** the grid result | Line 112: `extraction_id = compute_extraction_id(slide_id, config, ai_roi, tissue_mask_id)`, after line 99-109's grid call | Matches |
| `patch_service.py:145-146` | `actual_mpp_x/y` in preview response | Lines 145-146 exactly | Matches |
| `patch_service.py:261-275` | `_to_ai_config`, `allow_upsampling` is the **last** field | Function 261-275, `allow_upsampling=params.allow_upsampling` is the final kwarg | Matches — confirms D-05's "append after `allow_upsampling`" is positionally safe |
| `patch_service.py:306-316` | `_get_mpp` monkeypatch point | Lines 306-317 | Matches |
| `routes/patches.py:26,86` | `output_dir: str` field + its population | Line 26 field decl; line 86 `output_dir=str(out_dir),` | Matches |
| `routes/slides.py:25` | `data_dir=str(settings.resolved_data_dir)` | Line 25 exactly | Matches |
| `schemas/slides.py:28` | `data_dir: str` | Line 28 exactly | Matches |
| `schemas/tissue.py:77-91` | `PatchExtractionParams` | Lines 77-91 | Matches |
| `schemas/analysis.py:34-44` | `PatchExtractionSummary` | Lines 34-44 | Matches |
| `errors.py:23-76` | `WsiError`..`ExtractionConfigError` (422) | Lines 23-76, `ExtractionConfigError` 74-76 = 422 | Matches |
| `api.ts:32` | `data_dir: string;` | Line 32 | Matches |
| `api.ts:182` | `output_dir: string;` inside `PatchExtractionResponse` | Line 182 | Matches |
| `prepare_features.py:70` | `extraction_id` computed **before** the grid (line 78-79) | Line 70 id computation precedes lines 78-79 grid call | Matches — confirms D-13's "computed before the grid" defect description |
| `test_analysis_api.py:178-196` | `test_api_process_does_not_import_torch` | Function spans 178-194 (single `"torch" not in sys.modules` assertion today) | Matches — confirms D-41 adds new assertions, doesn't replace one |
| `test_patch_api.py:194` | reads `data["output_dir"]` | Line 194 exactly (confirmed via `grep -n`) | Matches |
| `test_phase2_real_svs.py:15` | `_DATA_DIR = Path(__file__).resolve().parents[3] / "data" / "raw"` | Line 15 exactly | Matches |
| `test_phase2_real_svs.py:179,184` | reads `data['output_dir']` / `data["output_dir"]` | Line 179 (print), line 184 (`out_dir = Path(...)`) | Matches exactly |
| `test_patch_extraction.py:78` | `pytest.raises(ValueError, match="finer")` | Line 78 exactly | Matches |
| `test_patch_extraction.py:275-285` | `test_max_patch_count_limit` actually tests `max_grid_patches=10` | Lines 275-285: `grid_config = PatchGridConfig(extraction=config, max_grid_patches=10)`, asserts `total_candidates <= 10` | Matches — confirms D-11's "today `max_patch_count` limits nothing" correction is accurate |
| `encoder_specs.py:37-47` | `PreprocessingConfig` positional order `(resize_to, interpolation, mean, std, ...)` | Lines 37-47 exactly, in that field order | Matches — confirms `PreprocessingConfig(224, "bicubic", IMAGENET_MEAN, IMAGENET_STD)` is positionally valid |
| `encoder_specs.py:125-126` | `encoder_weights_path` | Lines 125-126 | Matches |
| `encoder.py:64-81` | `Encoder(spec, module, device, weights_sha256)` | Lines 64-81 | Matches |
| `extractor.py:105-115` | `extract_features(*, ...)` keyword-only | Lines 105-115, `*,` at 106 | Matches |
| `docs/DECISIONS.md` "## Not yet decided" | at line 343 | `grep -n` confirms line 343 exactly | Matches |
| `docs/TODO.md:85` | the `output_dir` leak line to tick | `grep -n` confirms line 85 exactly | Matches |

**Also independently re-verified (not just spot-checked from citations):**
- `wsi_ai/runtime/` currently contains only `device.py` and `__init__.py` — no `paths.py`,
  `gpu_lease.py` or `filelock.py` exist yet. Confirms `spikelib`'s path helpers genuinely have no
  shared module to delegate to yet (D-17's premise is accurate).
- Suite baselines re-confirmed by `pytest --collect-only -q`: **wsi_ai 207** (38+22+15+19+11+13+
  23+9+27+13+6+11), **backend 88** (21+6+8+2+2+7+10+7+4+7+5+9), **experiments 4**. All three sums
  match CONTEXT's claimed baselines exactly. Vitest 16 / Playwright 1 were **not** re-run this
  session (out of the orchestrator's "pytest --collect-only only" scope for baseline confirmation);
  treat those two counts as carried over from CONTEXT.md, not independently re-verified here.
- `src/ai/pyproject.toml` and `src/backend/pyproject.toml` both declare `requires-python =
  ">=3.11,<3.15"`; the venv is Python 3.12.3 — inside range, and inside every new package's
  `requires_python` too (see Package Legitimacy Audit).
- `torch.__version__` in the venv is exactly `2.14.0+cu130` (import-time check; `pip show torch`
  alone hides the local version segment — a minor tool gotcha worth noting for future probes).

## Resolved Unknowns (items 04-CONTEXT.md marked UNVERIFIED)

All items below were researched read-only this session (no model load, no pip install, no network
call to GDC or Ollama's pull path). Provenance tags follow the project's convention.

### Ollama 0.32.4 API surface

| Question | Finding | Tag |
|---|---|---|
| `/api/chat` final streamed chunk fields | `done`, `total_duration`, `load_duration`, `prompt_eval_count`, `prompt_eval_duration`, `eval_count`, `eval_duration` — all present, all in **nanoseconds** except the counts | `[CITED: github.com/ollama/ollama/blob/main/docs/api.md]` |
| `format` accepting an inline JSON schema | Confirmed: `"format": {"type": "object", "properties": {...}, "required": [...]}` is accepted directly (as well as the simpler `"format": "json"`) | `[CITED: github.com/ollama/ollama/blob/main/docs/api.md]` |
| Unload via `POST /api/generate {"model", "keep_alive": 0}` | Confirmed: an empty-prompt generate call with `keep_alive: 0` unloads immediately; response has `"done_reason": "unload"`. `/api/ps` then omits the model (empty list observed live: `curl /api/ps` → `{"models":[]}` on this machine with nothing loaded) | `[CITED: docs.ollama.com/api/generate]` + `[VERIFIED: curl http://127.0.0.1:11434/api/ps → {"models":[]}]` |
| `/api/ps` fields | `name`, `model`, `size`, `size_vram`, `digest`, `details{format,family,parameter_size,quantization_level}`, `expires_at`, `context_length`. **No `gpu_fraction`-like field exists**; D-25's `size_vram` / `gpu_fraction` pair must be computed as `gpu_fraction = size_vram / size` in the spike itself, not read from the API | `[CITED: multiple sources incl. github.com/ollama/ollama/issues/4840]` |
| `/api/embed` `truncate`/`options.num_gpu` | Request accepts `{"model","input","truncate": bool, "options": {"num_gpu": 0}}`. `truncate` default `true`; `truncate:false` on an over-length input is documented to **return an error** rather than silently truncate — but note a live GitHub issue (#14186, filed against a recent Ollama build) reports `truncate` sometimes has no effect regardless of value. **Recommendation: SPK-02's D-28 overflow probe (`--out`, `http_status`, `error_head`) is the right test — do not assume the documented behaviour holds on 0.32.4 without measuring it** | `[CITED: docs.ollama.com/api/embed]` + `[CITED: github.com/ollama/ollama/issues/14186]` |
| `/api/tags` digest vs. registry manifest digest | Genuinely **UNVERIFIED** and cannot be resolved without pulling the model (forbidden this session). New finding: `/api/show` (which **is** callable read-only against an already-pulled model) does **not** expose any `digest` field at all — confirmed by a live local probe against `qwen3:30b-a3b-instruct-2507-q4_K_M` (`keys: license, modelfile, parameters, template, details, model_info, tensors, capabilities, modified_at`). So there is **no local cross-check** available between `/api/tags` and `/api/show`; the only comparison possible is `/api/tags`'s local digest vs. the digest shown on ollama.com's registry page for the tag, and that remains unverified until SPK-01 actually pulls | `[VERIFIED: curl -s .../api/show -d '{"model":"qwen3:30b-a3b-instruct-2507-q4_K_M"}' — no "digest" key in response]` |
| `systemctl show ollama -p Environment` readability | Confirmed readable without sudo; on this machine it shows no `OLLAMA_*` overrides (matches CONTEXT's claim, re-probed 2026-09-29) | `[VERIFIED: systemctl show ollama -p Environment]` |
| `journalctl -u ollama` readability (for `layers_offloaded`) | Confirmed readable without sudo (ordinary user, no `sudo` needed); recent GIN request log lines visible | `[VERIFIED: journalctl -u ollama -n 5 --no-pager]` |

### qdrant-client 1.19.1

| Question | Finding | Tag |
|---|---|---|
| `QdrantClient(location=":memory:")` | Confirmed: the constructor's `location` kwarg, when `":memory:"`, constructs a `QdrantLocal` instance with no server process | `[CITED: github.com/qdrant/qdrant-client/blob/master/qdrant_client/qdrant_client.py]` |
| `create_collection` signature | Confirmed to take `collection_name` and a `vectors_config=VectorParams(size=..., distance=...)` kwarg (not a bare positional `VectorParams`) — **minor correction to D-29's shorthand**: the call is `create_collection(collection_name, vectors_config=VectorParams(size=1024, distance=Distance.COSINE))`, not `create_collection(VectorParams(...))` | `[CITED: qdrant.tech/documentation/manage-data/collections, github.com/qdrant/qdrant-client]` |
| `query_points` parameters | Confirmed signature includes `collection_name, query, using, prefetch, query_filter, search_params, limit, offset, with_payload, with_vectors, score_threshold, ...` — `limit`, `with_payload`, `query_filter` (for `MatchAny`) are all present as named in D-29 | `[CITED: github.com/qdrant/qdrant-client source]` |
| Does `import qdrant_client` pull in torch? | No. PyPI's own package page states "minimal dependencies"; `fastembed`/`fastembed-gpu` (which could pull heavier deps) are **extras**, not defaults. Cross-checked against `Requires-Dist` (below): no `torch`/`transformers`/`sentence-transformers` entry outside the `fastembed` extras. Confirms D-29's `torch_in_sys_modules_after_import` expectation should read `false` | `[CITED: pypi.org/project/qdrant-client]` + `[VERIFIED: PyPI JSON API requires_dist for qdrant-client 1.19.1]` |
| Release recency | 1.19.1 published 2026-09-16 per PyPI JSON API (`upload_time`); release notes (GitHub tag v1.19.1) describe token-aware `MatchAny` in local mode and local-mode payload/write fixes — consistent with "current" as of the 2026-09-28 research date | `[VERIFIED: pypi.org/pypi/qdrant-client/1.19.1/json]` |

### timm 1.0.30

| Question | Finding | Tag |
|---|---|---|
| `pretrained_cfg_overlay={"file": path}` under offline load | Confirmed idiom: `timm.create_model(name, pretrained=True, pretrained_cfg_overlay=dict(file=path))` overrides the pretrained config's source with a local file, bypassing any URL/hub lookup | `[CITED: github.com/huggingface/pytorch-image-models discussions #1950, #2069; huggingface.co/docs/timm/en/hf_hub]` |
| `reset_classifier(0)` | Standard timm API to strip the classification head (`m.reset_classifier(0, '')` removes both the head and its pooling label), used for feature extraction | `[CITED: huggingface.co/docs/timm]` |
| ConvNeXtV2 `forward_head(..., pre_logits=True)` | Confirmed via timm's own `convnext.py` source: `forward_head(self, x, pre_logits=False)` applies `global_pool → norm → flatten → drop`, and returns that pre-logit tensor directly when `pre_logits=True` (skips the final `fc`) | `[CITED: github.com/huggingface/pytorch-image-models/blob/main/timm/models/convnext.py]` |
| Swin-T `forward_features` output layout | Confirmed **NHWC** (not NCHW): for `swin_base_patch4_window7_224` the stage shapes are reported as `[1,56,56,128] → [1,28,28,256] → [1,14,14,512] → [1,7,7,1024]`. `forward_features` bypasses pooling entirely, so `.mean((1,2))` (spatial dims 1 and 2, i.e. H and W in NHWC) is the correct pre-logit pooling — exactly as D-32(b) specifies | `[CITED: huggingface.co/docs/timm feature-extraction docs]` |
| `torch.hub.download_url_to_file` following a 302 (HF `resolve/<rev>/model.safetensors`) redirect | Genuinely **UNVERIFIED**, and could not be resolved from docs alone: the function builds a `urllib.request.Request` and calls `urlopen()`, which by default follows redirects via Python's standard `http_error_302` handler — but multiple PyTorch GitHub issues report redirect-handling failures in specific circumstances (proxy/auth edge cases). **This confirms D-31's own fallback plan (a streamed `urllib.request` fallback with sha256+size verification) is the correct hedge — do not remove it** | `[CITED: github.com/pytorch/pytorch/issues/39657, #33233; torch.hub source]` — remains `[ASSUMED]` that it will work for the *specific* HF CDN/xet redirect chain until SPK-03 actually measures `redirect_followed` |
| PyPI recency / metadata | 1.0.30 published 2026-09-22 (`upload_time`); `Requires-Dist`: `torch`, `torchvision`, `pyyaml`, `huggingface_hub`, `safetensors` — **no version pins on any of them** | `[VERIFIED: pypi.org/pypi/timm/1.0.30/json]` |

### WeasyPrint 70 (correction of substance)

| Question | Finding | Tag |
|---|---|---|
| Current `url_fetcher` API | D-37/CONTEXT describes "a custom `url_fetcher` allows only `data:` ... delegating to WeasyPrint's default" and flags `fetcher_api` as UNVERIFIED. The actual v70 API is cleaner than that description: WeasyPrint 68 deprecated the old `default_url_fetcher()` function pattern and introduced a `weasyprint.urls.URLFetcher` **class** with a constructor signature `URLFetcher(timeout=10, ssl_context=None, http_headers=None, allowed_protocols=None, allow_redirects=True, fail_on_errors=False, **kwargs)`. **Restricting to `data:` URIs only is a one-line `URLFetcher(allowed_protocols=['data'])`** — no custom subclass or manual delegation needed. Pass it as `HTML(string=..., url_fetcher=fetcher).write_pdf(...)`. **Recommendation for the SPK-05 planner: use `allowed_protocols=['data']` directly; record `fetcher_api: "URLFetcher(allowed_protocols)"` in the JSON instead of a hand-rolled function**, which simplifies D-37's implementation and removes one UNVERIFIED item outright | `[CITED: doc.courtbouillon.org/weasyprint/stable/api_reference.html]` |
| Pango version requirement | WeasyPrint 70 requires **Pango ≥ 1.44.0**; installed system Pango is **1.52.1** — satisfies with margin | `[CITED: doc.courtbouillon.org/weasyprint/stable/first_steps.html]` + `[VERIFIED: pkg-config --modversion pango → 1.52.1]` |
| `HTML(string=...).write_pdf()` needs anything new | No new required argument beyond passing `url_fetcher=` when a custom fetcher is desired; nothing else changed for the basic single-call render path | `[CITED: doc.courtbouillon.org/weasyprint/stable/api_reference.html]` |
| Vendored Noto font sha256 prefixes | Re-measured this session; **exact match** to CONTEXT's claimed prefixes: `NotoSans-Regular.ttf` → `89c3c497f618fdaa…`, `NotoSans-Bold.ttf` → `e83493c945848ecd…`, `NotoSansMono-Regular.ttf` → `6b692c4b6d15ccf5…` | `[VERIFIED: sha256sum /usr/share/fonts/truetype/noto/NotoSans-{Regular,Bold}.ttf /usr/share/fonts/truetype/noto/NotoSansMono-Regular.ttf]` |
| `pdffonts`/`pdftotext` availability | Both present at `/usr/bin/pdffonts`, `/usr/bin/pdftotext` | `[VERIFIED: which pdffonts pdftotext]` |
| PyPI recency | 70.0 published 2026-09-08 | `[VERIFIED: pypi.org/pypi/weasyprint/70.0/json]` |

### Dependency compatibility (the "biggest install risk")

Checked each new package's declared `Requires-Dist` / `Requires-Python` against the **installed**
pinned stack: `torch==2.14.0+cu130`, `torchvision==0.29.0+cu130`, `numpy==2.5.3`,
`pydantic==2.13.5`, Python `3.12.3` (all four re-confirmed this session via `pip show`/import).

| Package (pin) | `Requires-Python` | Declared constraint relevant to the pinned stack | Conflict? |
|---|---|---|---|
| qdrant-client 1.19.1 | `>=3.10` | `numpy>=1.26; python_version=="3.12"` (2.5.3 ✓); `pydantic!=2.0.*,!=2.1.*,!=2.2.0,>=1.10.8` (2.13.5 ✓); `grpcio>=1.41.0`; `protobuf>=3.20.0`; `httpx[http2]>=0.20.0` (installed httpx 0.28.1 ✓) | **None declared** |
| timm 1.0.30 | `>=3.8` | `torch` (unpinned); `torchvision` (unpinned); `huggingface_hub` (unpinned); `safetensors` (unpinned) | **None declared** — timm places no upper/lower bound on the already-installed torch/torchvision at all |
| weasyprint 70.0 | `>=3.10` | `pydyf>=0.11.0`; `cffi>=0.6`; `tinycss2>=1.5.0`; `Pillow>=9.1.0`; `fonttools[woff]>=4.59.2` — none of these touch numpy/pydantic/torch | **None declared** |

**New finding not anticipated by CONTEXT:** `huggingface_hub` (a transitive dependency of `timm`,
current PyPI version **2.0.0**, `requires_python>=3.10`) declares `Requires-Dist: httpx2<3,>=2.0.0`
— **not** `httpx`. `httpx2` is a real, separately-published PyPI package (confirmed: `pypi.org/pypi/
httpx2/json` returns HTTP 200, summary "The next generation HTTP client", latest 2.13.1) that
coexists with the older `httpx` package already installed (0.28.1, required by `qdrant-client[http2]`
and the existing FastAPI stack — this project's own `starlette.testclient` already emits a
deprecation warning recommending `httpx2`, confirming this is a genuine, current ecosystem
transition, not a typo or a hallucinated dependency). **Action for the planner:** the D-19 dry-run
review checklist should explicitly note that a fresh `httpx2` package will appear in the dry-run
output (pulled by `huggingface_hub` via `timm`) — this is additive, not a stack change, and should
not be mistaken for a torch/numpy/pydantic version bump. `[VERIFIED: pypi.org/pypi/huggingface_hub/
2.0.0/json Requires-Dist; pypi.org/pypi/httpx2/json exists]`

**Conclusion:** no PyPA-declared conflict was found between any of timm 1.0.30, qdrant-client
1.19.1, weasyprint 70.0 (or their direct dependencies huggingface_hub 2.0.0 / safetensors 0.8.0)
and the pinned torch/torchvision/numpy/pydantic stack. This lowers, but does not eliminate, the
install risk CONTEXT flags — `constraints-spikes.txt` + the dry-run review (D-19) remain the correct
belt-and-braces defence against *transitive* resolver surprises this static check cannot see.

### GDC API (Range/206/Content-MD5/HEAD/status)

This session made **no live requests to GDC** (forbidden by the research scope). The project's own
prior research file `.planning/research/DATASET.md` (dated 2026-09-28, part of this project's
initial research phase, not re-derived here) already contains an empirically measured answer,
consistent with what CONTEXT cites:

- `GET /status` → `{"data_release":"Data Release 46.0 - August 10, 2026", "tag":"8.5.0", "status":"OK", ...}` `[CITED: .planning/research/DATASET.md:80-81 — previously measured by this project, not re-verified this session]`
- `HEAD /data/<id>` → **400 BAD REQUEST** (do not rely on HEAD) `[CITED: .planning/research/DATASET.md:439]`
- `GET /data/<id>` with `Range: bytes=0-15` → **206 PARTIAL CONTENT**, `Accept-Ranges: bytes`,
  `Content-Range: 0-15/230713723` (**no `bytes ` unit prefix observed** — confirms D-36's regex
  `^(?:bytes\s+)?(\d+)-(\d+)/(\d+|\*)$` correctly handles the *observed* unprefixed form as well as
  the RFC 7233 prefixed form), `Content-MD5: 02ad15c5…` (hex MD5 of the **whole** file, equal to the
  metadata `md5sum`) `[CITED: .planning/research/DATASET.md:137,439-440]`

**Recommendation:** treat these as `[CITED: previously measured, project-internal]` rather than
`[VERIFIED]` in this session's strict sense — SPK-04's own header-probe step (D-34) is what
re-confirms them live, and that is correctly scoped as a spike task, not a research task.

## Planning Pitfalls (not already covered in 04-CONTEXT.md's own risk table)

### 1. The `test_persistent_extraction` overwrite window in plan 04-02 (concrete, evidence-based)

04-CONTEXT.md's own risk table already names the general hazard ("A regression overwrites the real
CMU-1 manifest") and mitigates it with a safety copy (Task 1) and an explicit fingerprint check
(Task 8). This research adds a **more precise timing finding**:

- `src/backend/pyproject.toml`'s `[tool.pytest.ini_options]` sets `addopts = "-ra -q"` with **no
  marker filter** `[VERIFIED: read src/backend/pyproject.toml:41-47]`.
- `test_phase2_real_svs.py`'s `real_client` fixture is **module-scoped** and used, unconditionally,
  by every test in `TestRealSVSPhase2` including `test_persistent_extraction` (line 162), which
  `POST`s a real extraction that `patch_service.persist_extraction` writes to
  `real_svs_path.parent.parent / "processed"` — i.e. the **real** `data/processed/`, not a tmp dir
  `[VERIFIED: grep -n "def test_\|real_client" src/backend/tests/test_phase2_real_svs.py]`.
- Therefore **any** unfiltered `cd $REPO/src/backend && .venv/bin/python -m pytest -q` run —
  including the routine "Verify with pytest" instructions attached to 04-02's Tasks 3, 4, 6 (before
  Task 8's explicit fingerprint check) — will silently re-publish the real
  `data/processed/slide_f1b85e66658ec8c9/ext_8517d0cebf0b6e74/` manifest with whatever the
  *in-progress* (possibly buggy) code produces. If a bug in Tasks 3-7 changes the fingerprint, the
  real on-disk artifact is corrupted **before** the developer ever reaches Task 8's check — the
  safety copy is the only thing standing between that and data loss, and it is a *manual* recovery
  step, not a gate that prevents the corruption from happening.
- **Recommendation for the planner:** during 04-02 Tasks 2-7, instruct the executor to run only
  the *targeted* wsi_ai test files (`pytest tests/test_patch_extraction.py tests/test_patch_manifest.py
  -q`) and, for backend-side changes, explicitly deselect the real-SVS module (e.g.
  `pytest -q --ignore=tests/test_phase2_real_svs.py`) until Task 8's fingerprint check has passed
  once. Only then should the unfiltered full-suite commands in the plan's "Verify" block be run.
  This costs nothing (the targeted files are a strict subset of what "Verify with pytest" already
  needs to confirm at each task) and removes the corruption window entirely.

### 2. `git check-ignore --no-index` edge cases (scratch-repo reproduction)

Independently reproduced 04-CONTEXT.md's own claimed scratch-repo test this session (not merely
trusted): in a fresh `git init` repo, the **naive** rule (`data/*` + `!data/raw/README.txt`, no
`!/data/raw/` re-inclusion) reports `data/raw/README.txt` as **ignored** under `--no-index` (exit 0)
— reproducing the exact bug D-01 fixes — while the **D-01 block** (with `!/data/raw/` re-inclusion)
reports it as **not ignored** (exit 1) in both index and no-index modes, as intended.
`[VERIFIED: scratch git repo this session]` Two additional facts useful for writing
`test_repo_hygiene.py` robustly, not previously stated in CONTEXT:

- `git check-ignore --no-index -q <path>` works correctly on paths that **do not exist on disk** —
  no test fixture files need to be created for the parametrized "ignored" / "not ignored" path
  lists in D-03; the check is pure pattern matching against the working-tree path string.
  `[VERIFIED: git check-ignore --no-index -q data/processed/slide_x/ext_y/patches.h5 (nonexistent) → exit 0]`
- A path that resolves **outside** the repository root (e.g. containing `../`) makes
  `git check-ignore --no-index` exit **128** with a `fatal:` message, not exit 1. None of D-03's
  literal example paths contain `..`, so this does not affect the current test list, but it is worth
  a one-line defensive note if "Claude's Discretion" expands the parametrized path list later.
  `[VERIFIED: git check-ignore --no-index -q ../outside.txt → exit 128, "fatal: ... is outside repository"]`

### 3. pytest import-path collisions between `experiments/tests/conftest.py` and `experiments/spikes`

No existing `experiments/tests/conftest.py` or `experiments/tests/__init__.py` exists today
`[VERIFIED: find experiments -iname conftest.py → empty]`. `experiments/tests/test_experiment_scripts.py`
today imports `wsi_ai...` directly with no `sys.path` manipulation, relying entirely on `wsi_ai`
being pip-installed editable in the shared venv — confirming that `experiments/` has **no existing
sys.path convention** for D-17's new conftest to collide with. The verify commands in every 04-0x
plan scope pytest explicitly to `tests` (`cd experiments && ... pytest tests -q`), so
`experiments/spikes/*.py` (none of which match the `test_*.py` collection pattern) will never be
accidentally collected as test modules by those commands. The one genuine residual risk — a
developer manually running a bare `pytest experiments` (collecting `spikes/` too) instead of
`pytest experiments/tests` — would import a spike script as a module and execute any module-level
`argparse` setup; this is avoided by keeping all CLI parsing inside each spike's `if __name__ ==
"__main__":` guard (a standard convention this codebase already follows elsewhere, e.g.
`prepare_features.py`'s `main(argv=None)` pattern). No code change needed; worth a one-line note in
the spike script template so 04-03/04-04 don't regress it.

### 4. Running spike scripts from any CWD

Python automatically inserts the invoked script's own directory at `sys.path[0]`, so `import
spikelib` inside `experiments/spikes/spike_llm_runtime.py` will resolve correctly regardless of CWD
even without D-17's explicit `Path(__file__)`-based path helpers — but D-17's explicit approach is
still the right call, because (a) it is what supplies `repo_root()`/`raw_dir()`/etc. as *data*
values used inside the script logic (Python's automatic `sys.path[0]` insertion only helps module
*imports*, not application-level path resolution), and (b) it is robust to `python -m
experiments.spikes.spike_llm_runtime`-style invocation, where `sys.path[0]` is the CWD, not the
script's directory. No gap found here — D-17 is already the correct design.

## Environment Availability

| Dependency | Required By | Available | Version | Fallback |
|---|---|---|---|---|
| Ollama server | SPK-01, SPK-02 | ✓ | 0.32.4 | — |
| `qwen2.5:7b-instruct-q4_K_M` model | SPK-01 | ✗ (not pulled; only `qwen3:30b-a3b-instruct-2507-q4_K_M` and a Selene-1-Mini GGUF are present) | — | User action 2 (`ollama pull`) |
| `bge-m3:567m` model | SPK-02 | ✗ (not pulled) | — | User action 2 |
| timm, qdrant-client, weasyprint, safetensors, huggingface_hub | SPK-02/03/05 | ✗ (none installed in `src/backend/.venv`) | — | User action 1 (approved `pip install`) |
| torch, torchvision, numpy, pydantic (pinned baseline) | constraints-spikes.txt anchor | ✓ | `2.14.0+cu130` / `0.29.0+cu130` / `2.5.3` / `2.13.5` | — |
| `pdffonts`, `pdftotext` | SPK-05 | ✓ | (poppler-utils, system) | — |
| Pango | SPK-05 (WeasyPrint text shaping) | ✓ | 1.52.1 (≥ required 1.44.0) | — |
| System Noto fonts | SPK-05 | ✓ | sha256 prefixes match CONTEXT exactly | — |
| NVIDIA GPU + driver | SPK-01 (partial offload), SPK-03 (GPU microbench) | ✓ | RTX 3050 Laptop 4096 MiB total, 530 MiB used at probe time; driver 595.84 | — |
| Free RAM headroom | D-20 preflight (≥3.5 GiB refuse, ≥4.5 GiB warn threshold) | ✓ at probe time | 5.4 GiB available, 1.2 GiB swap used of 4.0 GiB | Re-check immediately before each measurement session (D-20 already requires this; free RAM swings with desktop load) |
| TCGA J2K/Aperio-JPEG slides | SPK-04 | ✗ (not downloaded; only `CMU-1.svs` present in `data/raw/`) | — | User action 4 |

**Missing dependencies with no fallback:** none — every missing dependency above has an explicit
user action already named in 04-CONTEXT.md's `<user_actions>` section.

## Package Legitimacy Audit

Ran the seam-equivalent check (`gsd-tools query package-legitimacy check --ecosystem pypi timm
qdrant-client weasyprint huggingface_hub safetensors`) against the exact pinned versions.

| Package | Registry | Pinned-version publish date | Downloads | Source Repo | Verdict (tool) | Disposition |
|---|---|---|---|---|---|---|
| `timm` | PyPI | 2026-09-22 | unknown (tool lookup returned null) | tool reported `none`, but PyPI metadata's own `project_urls.repository` gives `github.com/huggingface/pytorch-image-models` (a long-established, widely used project — Ross Wightman's `pytorch-image-models`, adopted throughout the CV community) | **SUS** (`too-new`, `unknown-downloads`, `no-repository`) | Flagged — planner must add `checkpoint:human-verify` before this install, per protocol. Context: the "too-new"/"no-repository" signals are artifacts of the tool checking the *specific 1.0.30 point release* and missing PyPI's own repository URL field, not evidence the package itself is new or unverified |
| `qdrant-client` | PyPI | 2026-09-16 | unknown | `github.com/qdrant/qdrant-client` (tool found it) | **SUS** (`too-new`, `unknown-downloads`) | Flagged — same caveat: this is the official Qdrant Python SDK, actively released (v1.19.1 changelog confirms ordinary incremental development, not a new/unknown project) |
| `weasyprint` | PyPI | 2026-09-08 | unknown | `weasyprint.org` (tool found it) | **SUS** (`too-new`, `unknown-downloads`) | Flagged — same caveat: WeasyPrint (CourtBouillon) is a well-known, long-running PDF library; only the 70.0 point release is recent |
| `huggingface_hub` | PyPI | 2026-09-24 | unknown | `github.com/huggingface/huggingface_hub` (tool found it) | **SUS** (`too-new`, `unknown-downloads`) | Flagged — transitive dependency of `timm`; official Hugging Face package |
| `safetensors` | PyPI | 2026-06-09 | unknown | `github.com/huggingface/safetensors` (tool found it) | **SUS** (`unknown-downloads` only) | Flagged — transitive dependency of `timm`; official Hugging Face package |

**Packages removed due to `[SLOP]` verdict:** none.
**Packages flagged as suspicious `[SUS]`:** all five above, uniformly, because the legitimacy
tool's download-count lookup is not wired to a live source for these registries (returns `null` for
every package checked, not specifically these) and its "too-new" heuristic fires on the *pinned
point release's* publish date rather than the project's age. All five are established,
non-anonymous, source-linked projects from well-known maintainers (Hugging Face ×3, Qdrant,
CourtBouillon). **Recommendation: the planner should still add a `checkpoint:human-verify` task
before the `pip install` step per protocol (D-19 already has an explicit approval gate — user
action 1 — which satisfies this), but should not treat the SUS verdict as a signal of package
impersonation or hallucination.** All five package names were independently confirmed to match
04-CONTEXT.md's D-19 pins exactly, and their PyPI `Requires-Dist`/`Requires-Python` metadata was
read directly from the registry this session (not sourced from training-data recall).

*Per the package-name provenance rule: `timm`, `qdrant-client`, `weasyprint`, `huggingface_hub` and
`safetensors` were all named in 04-CONTEXT.md (a prior research/planning artifact, itself dated
2026-09-28) before this session, not freshly discovered by this session's WebSearch. This session's
contribution is the PyPI JSON API confirmation of their `Requires-Dist`/versions/publish dates
(`[VERIFIED: PyPI JSON API]`), not the initial discovery of the names.*

## Validation Architecture

### Test Frameworks & Config

| Suite | Framework | Config file | Quick-run command | Full-suite command |
|---|---|---|---|---|
| wsi_ai (`src/ai`) | pytest 9.1.1 | `src/ai/pyproject.toml` `[tool.pytest.ini_options]` | `cd src/ai && ../backend/.venv/bin/python -m pytest -q tests/test_patch_extraction.py tests/test_patch_manifest.py` (targeted files touched by 04-02) | `cd src/ai && ../backend/.venv/bin/python -m pytest -q` (207 baseline + ~25 new) |
| backend (`src/backend`) | pytest 9.1.1 (`addopts = "-ra -q"`, **no marker filter** — `test_phase2_real_svs.py` runs unfiltered whenever `data/raw/*.svs` exists) | `src/backend/pyproject.toml:41-47` | `cd src/backend && .venv/bin/python -m pytest -q --ignore=tests/test_phase2_real_svs.py` (safe during 04-02 Tasks 2-7, see Pitfall 1) | `cd src/backend && .venv/bin/python -m pytest -q` then, separately, `.venv/bin/python -m pytest -q tests/test_phase2_real_svs.py -rs` (88 baseline + ~30 new) |
| experiments (`experiments/`) | pytest 9.1.1, no ini file found at `experiments/`; inherits pytest defaults + the new `experiments/tests/conftest.py` (D-17) | none today (created in 04-01) | `cd experiments && ../src/backend/.venv/bin/python -m pytest tests -q -k "not spike"` (once spike logic tests exist, to skip anything gated on live installs) | `cd experiments && ../src/backend/.venv/bin/python -m pytest tests -q` (4 baseline + ~36 new) |
| Frontend unit | vitest | `src/frontend/vite.config.ts`/`vitest` config (not modified this phase) | `cd src/frontend && npx vitest run` | same — 16 baseline (not independently re-run this session, see Code-Anchor Drift Check) |
| Frontend types | `tsc --noEmit` | `src/frontend/tsconfig.json` | `cd src/frontend && npx tsc --noEmit` | same |
| Frontend build | `vite build` | `src/frontend/vite.config.ts` | — (build is itself the full check) | `cd src/frontend && npx vite build` |
| Frontend E2E | Playwright | `src/frontend/playwright.config.ts` | — | `cd src/frontend && npx playwright test` (1 baseline) |

**Both Python suites' `addopts` were confirmed this session to carry no `-m` marker filter** — so
there is no built-in way to skip `test_phase2_real_svs.py` other than `--ignore` / `-k`; this is
the mechanism behind Pitfall 1 above and the recommended mitigation.

### Requirement → Test Map

| Req ID | Behaviour | Test type | Automated command | File exists? |
|---|---|---|---|---|
| HYG-01 | `.gitignore` correctness, `git ls-files data/` | integration (subprocess `git`) | `pytest tests/test_repo_hygiene.py -q` (backend) | ❌ Wave 0 (04-01 creates it) |
| HYG-01 | Benchmark JSON has no path/barcode/UUID/URL leaks | unit + integration | `pytest experiments/tests/test_benchmark_json_hygiene.py -q` | ❌ Wave 0 (04-01) |
| HYG-02 | MPP tolerance accept/reject boundary | unit | `pytest src/ai/tests/test_patch_extraction.py::TestMppTolerance -q` | ❌ Wave 0 (04-02) |
| HYG-02 | Extraction-ID/fingerprint identity regression (goldens) | unit, **must pass on unchanged code first** | `pytest src/ai/tests/test_patch_extraction.py::TestExtractionIdentityRegression -q` | ❌ Wave 0 (04-02 Task 1, test-first) |
| HYG-02 | Patch-count limits raise instead of truncate | unit | `pytest src/ai/tests/test_patch_extraction.py::TestPatchLimits -q` | ❌ Wave 0 (04-02) |
| HYG-02 | CMU-1 real extraction ID + fingerprint unchanged | **real-data integration**, must PASS not SKIP | `pytest src/backend/tests/test_phase2_real_svs.py::test_cmu1_extraction_id_and_fingerprint_unchanged -rs` | ❌ Wave 0 (04-02 Task 8), run in **isolation** (see Pitfall 1) |
| HYG-03 | No `output_dir`/`data_dir` in JSON responses | unit + integration | `pytest src/backend/tests/test_patch_api.py::test_extract_response_has_only_ids_and_counts src/backend/tests/test_patch_api.py::test_no_filesystem_paths_in_phase2_json_responses src/backend/tests/test_api_slides.py::test_health -q` | ❌ Wave 0 (04-01) |
| SPK-01 | Rate/decision/enum logic (offline, no server) | unit | `pytest experiments/tests/test_spike_llm_logic.py -q` | ❌ Wave 0 (04-03) |
| SPK-01 | Live Qwen2.5-7B measurement | **manual/checkpoint, not pytest** | operator runs `$PY experiments/spikes/spike_llm_runtime.py --model qwen2.5:7b-instruct-q4_K_M --expect-digest <sha> --out experiments/benchmarks/llm_runtime.json`, then `jq .decision experiments/benchmarks/llm_runtime.json` and the hygiene test | n/a — script, human-run measurement, per R-33 (no pytest marker for live Ollama in Phase 4) |
| SPK-02 | Embed-body shape, `/api/ps` eviction parser logic | unit | `pytest experiments/tests/test_spike_retrieval_logic.py -q` | ❌ Wave 0 (04-03) |
| SPK-02 | qdrant `:memory:` small round-trip | unit (`importorskip("qdrant_client")`) | `pytest experiments/tests/test_spike_retrieval_logic.py::test_qdrant_memory_small_roundtrip -q` | ❌ Wave 0 (04-03), only runs green after the approved install |
| SPK-02 | Live bge-m3 + qdrant measurement | **manual/checkpoint** | operator runs `spike_embedder_runtime.py` then `spike_qdrant_memory.py` | n/a |
| SPK-03 | Cosine-min rule, pinned-weights-table logic, license-gate-before-network | unit | `pytest experiments/tests/test_spike_encoder_logic.py -q` | ❌ Wave 0 (04-04) |
| SPK-03 | Live offline load + throughput + precision on CMU-1 | **manual/checkpoint** | operator runs `spike_timm_encoders.py fetch` then `run` | n/a |
| SPK-04 | Content-Range parsing, Aperio description parsing, TIFF-bytes parsing, report-has-no-UUIDs | unit | `pytest experiments/tests/test_spike_gdc_logic.py -q` | ❌ Wave 0 (04-04) |
| SPK-04 | Live GDC download + OpenSlide decode | **manual/checkpoint** | operator runs `select` → `download` → `report` | n/a |
| SPK-05 | `pdffonts` parsing, Noto-subset rule, NFC probe | unit | `pytest experiments/tests/test_spike_pdf_logic.py -q` | ❌ Wave 0 (04-04) |
| SPK-05 | Live WeasyPrint render smoke | unit (`importorskip("weasyprint")`, still requires the approved install) | `pytest experiments/tests/test_spike_pdf_logic.py::test_weasyprint_vi_render_smoke -q` | ❌ Wave 0 (04-04) |
| Estimates | Every ledger entry resolves or is deferred | unit + integration | `pytest experiments/tests/test_estimates_ledger.py::test_ledger_entries_resolve_or_are_deferred -q` | ❌ Wave 0 (04-04, only fully green after Task 6) |

**Wave 0 gaps (test-first, before implementation code lands):**
- [ ] `src/backend/tests/test_repo_hygiene.py` — HYG-01 (04-01 Task 2, before Task 1's `.gitignore` rewrite is verified with real `check-ignore` calls; the test itself proves the rewrite)
- [ ] `experiments/tests/conftest.py`, `test_spikelib.py`, `test_benchmark_json_hygiene.py` — shared spike fixtures (04-01 Task 5)
- [ ] wsi_ai `TestExtractionIdentityRegression` goldens — **must be written and pass on the UNCHANGED code before any HYG-02 code change lands** (04-02 Task 1, explicit test-first requirement already in CONTEXT; this research confirms the specific existing values — `ext_8517d0cebf0b6e74`, fingerprint `a66ef456…33da`, the 11-key `_config_to_dict` — are all still current as of 2026-09-29)
- [ ] `experiments/tests/test_spike_llm_logic.py`, `test_spike_retrieval_logic.py` (04-03), `test_spike_encoder_logic.py`, `test_spike_gdc_logic.py`, `test_spike_pdf_logic.py`, `test_estimates_ledger.py` (04-04) — all new, all offline-testable without any live model/network call

### Hard Constraints on Sampling Cadence

1. **GPU contention (D-20).** The wsi_ai suite contains `test_cuda_fp16_matches_fp32` and
   `test_cuda_extraction` (CUDA tests) that contend for the same 4 GB GPU Ollama uses during SPK-01/
   SPK-03. **No suite, build, `pip` run, or download may execute during a live measurement window**
   (SPK-01, SPK-02's embedder step, SPK-03's GPU microbench). The plan-level serialization (waves
   1→2→3→4, `depends_on`, R-37) already enforces this *between* plans; within a plan, the executor
   must not interleave a "run the suite" verification step with a "run the live spike" step in the
   same session.
2. **SPK-01..05 are not pytest-automatable for their live-measurement content.** Per R-33, no Phase
   4 pytest test calls a live Ollama server, GDC endpoint, or performs a real download — those are
   **human-run scripts** (operator invokes `$PY experiments/spikes/spike_*.py ...`, reviews
   `jq .decision`, and the automated proof is (a) the offline logic-test suite for each spike listed
   above, (b) `test_benchmark_json_hygiene.py` scanning the resulting JSON, and (c) `jq`/envelope
   shape assertions on the produced file). This is the correct and only honest way to validate
   SPK-01..05 under this project's honesty-level rules (R-23): a pytest test cannot assert a number
   it did not itself measure without either loading a model (forbidden in CI/this research) or
   becoming a flaky live-integration test the project explicitly chose not to write (R-33).
3. **Per-task quick command:** the single most-relevant offline logic-test file for the code just
   touched (see Requirement → Test Map). **Per-plan-merge:** the plan's own "Verify" block, run in
   the sequence the plan specifies (never the bare unfiltered `pytest -q` on backend before HYG-02's
   fingerprint gate — see Pitfall 1). **Phase gate:** all five suites green (wsi_ai, backend,
   experiments, vitest, Playwright) plus every `experiments/benchmarks/*.json` passing
   `test_benchmark_json_hygiene.py`, before `/gsd-verify-work`.

## Security Domain

`security_enforcement: true`, `security_asvs_level: 1`, `security_block_on: "high"` per
`.planning/config.json`. This phase is measurement/hygiene, not a new user-facing feature; the ASVS
surface is narrow but not zero.

### Applicable ASVS Categories

| ASVS Category | Applies | Standard Control |
|---|---|---|
| V2 Authentication | No | Phase 4 adds no auth surface |
| V3 Session Management | No | — |
| V4 Access Control | No | — |
| V5 Input Validation | **Yes** | `mpp_tolerance: float = Field(default=0.05, ge=0.0, le=0.10)` (D-12) — Pydantic-enforced bound, consistent with the existing schema pattern in `schemas/tissue.py`; `PatchCountLimitError`/`MppOutOfToleranceError` are explicit `ValueError` subclasses mapped to 422, never a silent truncation (D-11) — this is itself a security-relevant fix (silent truncation of "safety limits" is an availability/DoS-adjacent footgun) |
| V6 Cryptography | No new crypto | sha256 digest pinning (Ollama models, encoder weights, fonts) uses stdlib `hashlib`, matching the existing `weights.py:42-44` pattern — no hand-rolled crypto |
| V12 File & Resources | **Yes** | D-17's path confinement (`resolve_cli_path`, `--out` must resolve inside `benchmarks_dir()`, local artifacts confined to `data/` or a `WSI_*` dir) is exactly ASVS V12's path-traversal control, applied to a new CLI surface (the spike scripts) that did not exist before this phase |
| V14 Configuration | **Yes** | `.gitignore` correctness (HYG-01) is a data-exposure control: it prevents patient-derived artifacts (`data/raw/tcga_nsclc/...`, once SPK-04 downloads land) from ever being committed |

### Known Threat Patterns for This Stack

| Pattern | STRIDE | Standard Mitigation |
|---|---|---|
| Committed benchmark JSON leaking a TCGA barcode, GDC UUID, file path, or hostname | Information Disclosure | `spikelib.sanitize()` at write time (D-04) + `test_benchmark_json_hygiene.py` scanning every committed file, using the same anchored-pattern approach as the project's canonical `R-28` leak patterns (never a bare "no `/`" rule) |
| Path traversal via a spike's `--out`/local-artifact argument | Tampering / Information Disclosure | `resolve_cli_path` confinement to `benchmarks_dir()` / `data/` / `WSI_*` dirs (D-17), tested by `test_out_outside_benchmarks_refused` |
| A downloaded encoder-weights file or TCGA slide is corrupted or substituted in transit | Tampering | sha256 verification (`hash_prefix` on `torch.hub.download_url_to_file`, or the urllib fallback with explicit sha256+size check) before the file is trusted; MD5 verification against GDC metadata for slides (D-35) |
| A spike accidentally exfiltrates a raw filesystem path or the local username/hostname into a committed artifact | Information Disclosure | `host_snapshot()` explicitly excludes hostname/user (`test_host_snapshot_excludes_hostname_and_user`, D-18) |
| A `pip install` of a newly-added dependency silently upgrades torch/numpy/pydantic and breaks the CUDA-safety guarantees the rest of the codebase relies on | Tampering (supply chain) | `constraints-spikes.txt` pins the four installed versions; dry-run review before the real install (D-19); this research's dependency-compatibility check found no *declared* conflict, but the dry-run remains the authoritative gate |

## Assumptions Log

| # | Claim | Section | Risk if Wrong |
|---|-------|---------|---------------|
| A1 | Ollama 0.32.4's actual runtime behaviour for `truncate:false` on an over-length `/api/embed` input matches the documented "return an error" behaviour, rather than the silent-truncation bug reported in a live GitHub issue on a different build | Resolved Unknowns → Ollama `/api/embed` | If wrong, D-28's `http_status`/`error_head` fields will simply record whatever actually happens (the spike is measurement-only), so the risk is limited to a documentation-vs-reality surprise, not a broken test — but the ADR-30 draft's characterization of the behaviour should quote the measured value, not the doc |
| A2 | `torch.hub.download_url_to_file`'s `urlopen()`-based redirect handling will successfully follow the specific 302 chain Hugging Face's CDN/xet layer uses for `resolve/<rev>/model.safetensors` URLs | Resolved Unknowns → timm | If wrong, SPK-03's `download_method`/`redirect_followed` fields correctly fall back to the streamed urllib path already specified in D-31 — no plan change needed, this is exactly what that fallback exists for |
| A3 | The `/api/tags` digest for a freshly-pulled `qwen2.5:7b-instruct-q4_K_M` will equal the digest `sha256:845dbda0ea48ed749caafd9e6037047aa19acfcfd82e704d7ca97d631a0b697e` pinned in 04-CONTEXT.md D-22 | SPK-01 preflight | If wrong, D-22's own BLOCKED-on-mismatch path (with `--allow-digest-mismatch` as an explicit override) already handles it correctly — this is a genuine open question, not a planning gap |
| A4 | qdrant-client's `create_collection` call in the eventual spike script uses the keyword form `create_collection(name, vectors_config=VectorParams(...))` rather than D-29's shorthand `create_collection(VectorParams(...))` | Resolved Unknowns → qdrant-client | Low risk — this is a minor API-shape correction the planner should pass to the executor verbatim; using the wrong form would simply raise a `TypeError` at spike-script write time, caught immediately by the offline logic tests, not a silent measurement error |

## Open Questions (RESOLVED)

All three questions are resolved at the planning level: each is handled by a concrete plan task and
its live answer is measured during execution (2026-09-29, `/gsd-plan-phase 4`).

1. **Does `/api/tags`'s locally-computed digest equal the digest ollama.com's registry publishes
   for `qwen2.5:7b-instruct-q4_K_M`?**
   - What we know: `/api/tags` and `/api/ps` both expose a `digest` field in the standard
     `sha256:<hex>` form; `/api/show` exposes no digest at all (confirmed this session).
   - What's unclear: whether Ollama's local blob-manifest digest is byte-identical to what the
     registry API/web page shows for the same tag, across all Ollama versions.
   - Recommendation: D-22 already records both and treats a mismatch as BLOCKED-unless-overridden.
     No change needed; this is correctly deferred to the live SPK-01 measurement.
   - RESOLVED: 04-03-PLAN.md Tasks 1 and 5 (digest check in the preflight; mismatch → BLOCKED unless
     `--allow-digest-mismatch`, which is recorded; threat T-04-14).

2. **Will `torch.hub.download_url_to_file` follow the Hugging Face 302 redirect for the two pinned
   encoder weight files without modification?**
   - What we know: Python's `urlopen()` follows 302s by default; multiple PyTorch GitHub issues
     report edge-case redirect failures, none specific to the HF `resolve/<rev>/...safetensors`
     path pattern used here.
   - What's unclear: whether this specific CDN/xet redirect chain is one of the edge cases.
   - Recommendation: D-31's urllib fallback (already specified) is the correct hedge; no plan
     change needed.
   - RESOLVED: 04-04-PLAN.md Task 2 (`fetch` falls back to a streamed urllib download with sha256 + size
     verification and records `download_method` / `redirect_followed`).

3. **What does the D-19 `pip install --dry-run` actually resolve `huggingface_hub` and `safetensors`
   to, and does that pull in `httpx2` as a net-new package (as this research's static PyPI check
   suggests) without disturbing the pinned `httpx` 0.28.1?**
   - What we know: `huggingface_hub` 2.0.0's own declared dependency is `httpx2`, a distinct,
     real PyPI package from `httpx`; neither conflicts with the pinned torch/numpy/pydantic.
   - What's unclear: exact resolved version of `huggingface_hub`/`safetensors`/`httpx2` pip will
     pick at install time (this could differ slightly from the "latest" versions checked here if a
     transitive constraint from `qdrant-client` or `weasyprint` narrows the resolver's choice).
   - Recommendation: the D-19 dry-run review step (already in the plan) is exactly the right place
     to confirm this; flag in the executor's task notes that seeing a new `httpx2` package in the
     dry-run output is expected and not itself a red flag.
   - RESOLVED: 04-03-PLAN.md Tasks 8–9 (dry-run report lists `httpx2` as an expected newcomer; the task
     fails if torch, torchvision, numpy, pydantic or httpx would change; user approval is a blocking checkpoint).

## Sources

### Primary (HIGH confidence)
- Local read-only probes this session: `pytest --collect-only -q` (wsi_ai/backend/experiments),
  `pip show`/`pip list` in `src/backend/.venv`, `curl` against the local Ollama daemon
  (`/api/version`, `/api/tags`, `/api/ps`, `/api/show`), `nvidia-smi`, `free -h`,
  `systemctl show ollama -p Environment`, `journalctl -u ollama`, `sha256sum` on the vendored Noto
  fonts, `pkg-config --modversion pango`, a scratch `git init` repro of the `.gitignore` fix, and
  direct `Read` of every code anchor in the Code-Anchor Drift Check table above.
- PyPI JSON API (`pypi.org/pypi/<pkg>/<version>/json`) for `qdrant-client`, `timm`, `weasyprint`,
  `huggingface_hub`, `safetensors`, `httpx2` — `Requires-Dist`, `Requires-Python`, `upload_time`.
- `github.com/ollama/ollama/blob/main/docs/api.md` (official Ollama API reference).
- `docs.ollama.com/api/generate`, `docs.ollama.com/api/embed` (official Ollama docs site).
- `doc.courtbouillon.org/weasyprint/stable/{api_reference,first_steps}.html` (official WeasyPrint
  70 docs).
- `github.com/huggingface/pytorch-image-models/blob/main/timm/models/convnext.py` (timm source).
- `github.com/qdrant/qdrant-client` source + `qdrant.tech/documentation` (official Qdrant docs).
- `.planning/research/DATASET.md` (this project's own prior, dated research — cited, not
  re-derived, for GDC Range/Content-MD5/HEAD facts that this session could not re-measure live).

### Secondary (MEDIUM confidence)
- `huggingface.co/docs/timm` pages (feature extraction, HF Hub loading) — official docs mirrored
  on Hugging Face's site rather than the primary GitHub repo.
- GitHub issue threads (`ollama/ollama#4840`, `#14186`; `pytorch/pytorch#39657`, `#33233`) —
  real, dated, but describe specific bug reports rather than authoritative current-behaviour specs;
  used only to flag genuine residual uncertainty (Open Questions 1-2), not as the basis for any
  locked claim.

### Tertiary (LOW confidence)
- None relied upon for any claim in this document; anything the WebSearch tool could not confirm
  against an official doc, source file, or local probe is listed in Open Questions or the
  Assumptions Log instead of being stated as fact.

## Metadata

**Confidence breakdown:**
- Code-anchor accuracy: HIGH — every cited anchor was read directly this session, zero drift found.
- Repo-hygiene mechanics (HYG-01): HIGH — independently reproduced in a scratch repo, not just
  trusted from CONTEXT.
- Third-party API surfaces (Ollama/qdrant-client/timm/WeasyPrint): MEDIUM-HIGH — resolved via
  official docs/source/PyPI JSON API this session, but the live numeric behaviour (SPK-01..05) is
  correctly left to the spikes themselves, not asserted here.
- GDC API behaviour: MEDIUM — cited from this project's own prior (2026-09-28) empirical
  measurement in DATASET.md; not re-verified live this session (network access to GDC forbidden).
- Dependency-compatibility conclusion (no declared conflict): MEDIUM-HIGH — based on each
  package's own declared `Requires-Dist`, which cannot see transitive resolver surprises; the D-19
  dry-run remains the authoritative check.

**Research date:** 2026-09-29
**Valid until:** 30 days for the repo-hygiene/code-anchor findings (stable until the next code
change); 7 days for the Ollama/PyPI version/publish-date findings (fast-moving registries); the
GDC-API citation should be re-verified live the moment SPK-04 actually runs (D-34's header probe).
