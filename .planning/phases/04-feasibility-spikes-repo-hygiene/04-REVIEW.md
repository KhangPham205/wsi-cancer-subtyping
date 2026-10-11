---
phase: 04-feasibility-spikes-repo-hygiene
reviewed: 2026-10-11T00:00:00Z
depth: standard
files_reviewed: 61
files_reviewed_list:
  - AGENTS.md
  - docs/ARCHITECTURE.md
  - docs/DECISIONS.md
  - docs/DEV_GUIDE.md
  - docs/phase4-report.md
  - docs/TODO.md
  - experiments/benchmarks/embedder_runtime.json
  - experiments/benchmarks/estimates_ledger.json
  - experiments/benchmarks/gdc_download.json
  - experiments/benchmarks/llm_runtime.json
  - experiments/benchmarks/qdrant_memory.json
  - experiments/benchmarks/timm_encoders.json
  - experiments/benchmarks/weasyprint_vi.json
  - experiments/prepare_features.py
  - experiments/README.md
  - experiments/spikes/build_estimates_ledger.py
  - experiments/spikes/constraints-spikes.txt
  - experiments/spikes/fixtures/embed_texts.json
  - experiments/spikes/fixtures/llm_prompt_en.json
  - experiments/spikes/fixtures/llm_prompt_vi.json
  - experiments/spikes/ollamalib.py
  - experiments/spikes/README.md
  - experiments/spikes/requirements-spikes.txt
  - experiments/spikes/spike_embedder_runtime.py
  - experiments/spikes/spike_gdc_download.py
  - experiments/spikes/spikelib.py
  - experiments/spikes/spike_llm_runtime.py
  - experiments/spikes/spike_qdrant_memory.py
  - experiments/spikes/spike_timm_encoders.py
  - experiments/spikes/spike_weasyprint_vi.py
  - experiments/tests/conftest.py
  - experiments/tests/test_benchmark_json_hygiene.py
  - experiments/tests/test_estimates_ledger.py
  - experiments/tests/test_prepare_manifest_tolerance.py
  - experiments/tests/test_spike_constraints.py
  - experiments/tests/test_spike_encoder_logic.py
  - experiments/tests/test_spike_gdc_logic.py
  - experiments/tests/test_spikelib.py
  - experiments/tests/test_spike_llm_logic.py
  - experiments/tests/test_spike_pdf_logic.py
  - experiments/tests/test_spike_retrieval_logic.py
  - .gitignore
  - src/ai/tests/test_patch_extraction.py
  - src/ai/tests/test_patch_manifest.py
  - src/ai/wsi_ai/imaging/patch_extraction.py
  - src/ai/wsi_ai/imaging/patch_manifest.py
  - src/ai/wsi_ai/imaging/patch_sampling.py
  - src/backend/app/api/routes/patches.py
  - src/backend/app/api/routes/slides.py
  - src/backend/app/errors.py
  - src/backend/app/schemas/analysis.py
  - src/backend/app/schemas/slides.py
  - src/backend/app/schemas/tissue.py
  - src/backend/app/services/analysis_service.py
  - src/backend/app/services/patch_service.py
  - src/backend/tests/test_analysis_api.py
  - src/backend/tests/test_api_slides.py
  - src/backend/tests/test_patch_api.py
  - src/backend/tests/test_phase2_real_svs.py
  - src/backend/tests/test_repo_hygiene.py
  - src/frontend/src/services/api.ts
findings:
  critical: 0
  warning: 8
  info: 9
  total: 17
status: issues_found
---

# Phase 4: Code Review Report

**Reviewed:** 2026-10-11
**Depth:** standard
**Files Reviewed:** 61
**Status:** issues_found

## Summary

Reviewed the spike scripts and shared libraries, the MPP-tolerance and patch-count-limit changes in `wsi_ai.imaging` and the backend, the path-free response changes, the repo-hygiene tests and `.gitignore`, the committed benchmark JSONs, and the docs.

The offline suites (`experiments/tests` plus `test_repo_hygiene.py`) pass (all dots, no failures).

The explicit security boundaries mostly hold:
- The Ollama client refuses any path outside `ALLOWED_PATHS` before it builds a request, and has no pull method.
- The GDC Range reader raises `ProbeError` on any non-206 status before it reads a body.
- MD5 is checked before `os.replace` in `download_role`, and sha256 before `os.replace` in `fetch_pin`.
- The licence gate in `cmd_fetch` runs before any network call.
- CLI paths go through `resolve_cli_path` confinement, and slide identities are validated by `slide_paths`.
- The committed benchmark JSONs contain no TCGA barcode, GDC UUID, slide file name, absolute path, URL, host name or user name. I grepped them for these patterns, including the real host and user name.
- The MPP tolerance geometry, the extraction-ID compatibility rule and the `PatchCountLimitError` to 422 mapping are correct. I traced the clamping, the analytic candidate count and the handler ordering.

There are no BLOCKERs. The warnings below are real weaknesses, and two of them are verified weaknesses in the privacy and data boundary the phase exists to enforce:
- The new `.gitignore` anchoring un-ignores nested `data/` directories.
- The committed-JSON sanitizer lets mid-string absolute paths through.

## Warnings

### WR-01: Anchored `.gitignore` rules stop ignoring nested `data/` directories (data-boundary regression)

**File:** `.gitignore:224-228`
**Issue:** The old rules `data/raw/*`, `data/processed/`, `data/models/` and `data/jobs/` were unanchored and matched `data/` at any depth. The replacement `/data/*`, `/data/raw/*` is anchored to the repo root. I verified this with `git check-ignore --no-index -v`. These paths are now NOT ignored:
- `src/backend/data/raw/x.svs`
- `src/backend/data/processed/s/e/patches.h5`
- `src/backend/data/models/encoders/m/model.safetensors`
- `src/backend/data/jobs/jobs.sqlite3`
- `src/data/raw/x.svs`
- `experiments/data/raw/a.svs`

`docs/DEV_GUIDE.md:83` states that relative `WSI_*` paths resolve against `src/backend`. `WSI_DATA_DIR=data/raw` or `WSI_PROCESSED_DIR=data/processed` run from `src/backend` therefore lands slides, HDF5 manifests, weights and the job SQLite store in a directory that `git add -A` will stage. `docs/TODO.md:31` records that a test once pointed at `src/data/raw`, so the nested case has already happened. `test_repo_hygiene.py` only probes root-level `data/...` paths, so it cannot catch this. The unanchored rules were broader on purpose.
**Fix:** Keep the root rules and restore nested protection. Add the nested patterns and extension-based safety nets, and extend `DATA_ARTIFACTS` with `src/backend/data/raw/x.svs` and `src/backend/data/processed/s/e/patches.h5`.
```gitignore
**/data/*
!/data/raw/
**/data/raw/*
!/data/raw/README.txt
*.svs
*.part
*.safetensors
*.sqlite3
```
Re-check that `SOURCE_PATHS` still passes, in particular `src/ai/wsi_ai/reporting/fonts/NotoSans-Regular.ttf`.

### WR-02: `sanitize` lets mid-string absolute paths through, so `safe_error_head` and committed notes can leak paths

**File:** `experiments/spikes/spikelib.py:84-95`
**Issue:** `PATH_LIKE` anchors the generic absolute-path alternative with `^/`. Mid-string paths are caught only for `/home/`, `/media/`, `/Users/` and `tcga_nsclc/`. I ran `sanitize` on these values and all passed:
- `"open failed: /var/lib/ollama/x"`
- `"a /mnt/data/b"`
- `"line1\n/etc/passwd"`
- `"a;/root/.ssh/id"`
- `"see ~/foo"`
- `"x\nC:\\Users"`

`ollamalib.safe_error_head` (`ollamalib.py:106-122`) relies on `sanitize` to redact the first 200 characters of an Ollama error body. Those bodies typically look like `failed to open /usr/share/ollama/.ollama/models/blobs/...`, which would be committed verbatim into `error_head` fields. A lower-case barcode (`tcga-ab-1234`) also passes, because `TCGA_BARCODE` is case-sensitive. `redact_env` (`spike_llm_runtime.py:236-248`) keeps every `OLLAMA_*` value that survives `sanitize`. That would include a LAN address in `OLLAMA_HOST`, since there is no IP or e-mail rule. The committed JSONs are clean today (`ollama_env: {}`, `error_head` is a fixed message), so this is a latent leak, not a present one.
**Fix:** Detect path-like tokens anywhere in the string. Make the barcode pattern case-insensitive, and add a rule for dotted-quad IPs:
```python
PATH_LIKE = re.compile(
    r"""(?:^|[\s"'=:(\[,;])/(?!api/(?!.*\.\.)[A-Za-z0-9_./{}-]*(?:$|[\s"')\],;]))[^\s]
    | ^[A-Za-z]:[\\/] | (?:^|\s)[A-Za-z]:[\\/] | ^\\\\ | (?:^|\s)~/ | ^file:// | ^data/
    | tcga_nsclc/ | /home/ | /media/ | /Users/
    | \.(?:svs|tif|tiff|csv|h5|pt|safetensors|part)(?![A-Za-z0-9_])""",
    re.VERBOSE | re.IGNORECASE,
)
TCGA_BARCODE = re.compile(r"TCGA-[0-9A-Z]{2}-[0-9A-Z]{4}", re.IGNORECASE)
IPV4 = re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b")
```
Also add test cases for the strings above. In `redact_env`, keep only an allowlist of known non-host `OLLAMA_*` names (`OLLAMA_KV_CACHE_TYPE`, `OLLAMA_FLASH_ATTENTION`, `OLLAMA_NUM_PARALLEL`, `OLLAMA_MAX_LOADED_MODELS`, `OLLAMA_KEEP_ALIVE`).

### WR-03: `write_result` can emit invalid JSON (`NaN` / `Infinity`)

**File:** `experiments/spikes/spikelib.py:150-181, 641`
**Issue:** `sanitize` accepts any `float`, and `json.dumps(..., ensure_ascii=False)` defaults to `allow_nan=True`. I verified that `sanitize(float('nan'))` passes and that `json.dumps({"a": nan})` writes `{"a": NaN}`. Several spike values can plausibly be NaN or inf: ratios over zero rates, `cosine_stats` on degenerate rows, `mb_per_s`. The committed file would then fail strict JSON parsers (for example the frontend, `jq`, other languages), and the failure would only surface later. The hygiene test uses Python's lenient `json.loads`, so it would not notice either.
**Fix:** Reject non-finite floats in `sanitize` and make the dump strict:
```python
elif isinstance(value, float):
    if not math.isfinite(value):
        raise SanitizeError(pointer, "non_finite")
elif value is None or isinstance(value, (bool, int)):
    return
...
payload = json.dumps(env, indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False) + "\n"
```

### WR-04: WeasyPrint fetcher-lock evidence is vacuous for the https probe, and the control result is ignored by the verdict

**File:** `experiments/spikes/spike_weasyprint_vi.py:192-196, 245-258, 321-350`
**Issue:** "Refused" is inferred from a log record that contains the probe URL (`"example.invalid" in m`).
- If the lock did not work, WeasyPrint would try to fetch `https://example.invalid/x.png`. A `.invalid` host can never resolve, so it would log a "Failed to load image at ... (<DNS error>)" message that also contains `example.invalid`. The https probe therefore counts as "refused" with or without the `allowed_protocols=['data']` lock. It also means an unlocked run would attempt a DNS lookup.
- The `file:` probe is meaningful only through the control render. `control_loaded` is "no log record mentioned the file", which is an absence-of-evidence check.
- `decide()` never looks at `control_default_fetcher_loads_file_probe`. A False control would still yield `verdict: go`.
- `docs/phase4-report.md` section 7 states the lock is what blocked the probes ("nên chính khóa này chặn nó"). That claim is only supported for the `file:` probe.
- `test_spike_pdf_logic.py` asserts `refused_count == 2` and inherits the same blind spot.

The ADR-31 "go" for the Phase 15 D-49/D-50 fetcher lock, and the Phase 15 hardening that builds on it, are therefore weaker than documented.
**Fix:** Assert on the refusal reason and on request counts instead of on the URL alone.
- Match the specific refusal text of the locked fetcher (record the exact message once from a real run).
- Or serve the probes from a local `http.server` on `127.0.0.1` and assert that it received zero requests with the lock and one request in the control.
- Add `reasons.append("fetcher_control_failed")` to `decide()` when `control_default_fetcher_loads_file_probe` is not True.
- Soften the report sentence to cover the `file:` probe only until then.

### WR-05: GDC download writes unbounded bytes in the resume, restart and "server ignored Range" paths

**File:** `experiments/spikes/spike_gdc_download.py:552-558, 572-577, 584-589`
**Issue:** Only stage 1 passes a byte limit (`limit_bytes=interrupt`). The three later `write_stream(..., limit_bytes=None)` calls stream the whole body to disk with no cap tied to `task.size`. The disk guard (`budget_ok`, `max_slide_ok`) trusts the declared GDC size only. A misbehaving server or proxy, a wrong `Content-Length`, or a 200 that ignores `Range` and keeps sending can exhaust the disk or exceed the operator's `--max-total-gib` before the MD5 check ever runs. The `.part` is deleted only after the full stream ends, so a runaway stream is never stopped.
**Fix:** Cap every stream at the declared size plus one byte and treat overflow as a failure:
```python
remaining = task.size - part.stat().st_size if append else task.size
written, hit = write_stream(chunks, part, limit_bytes=remaining + 1, append=append, on_chunk=...)
if hit:  # more bytes than declared
    raise DownloadError("body exceeded the declared size")
```
Apply it in the resume (206), restart and 200 branches. For resume the cap is `task.size - part_len + 1`.

### WR-06: A missing or mistyped `--selection` in `report` overwrites the committed result with a misleading BLOCKED

**File:** `experiments/spikes/spike_gdc_download.py:785-791, 987-988, 1233-1266`
**Issue:** `load_selection` returns `None` for a non-existent file. `cmd_report` passes `selection=None` to `build_report_envelope`, which yields `blocked("user_declined_download")`, and `write_result` then replaces `experiments/benchmarks/gdc_download.json`. A simple typo in `--selection` therefore silently destroys a REAL-VERIFIED committed artifact and labels the replacement "user declined download". That reason is also wrong for the typo case. `cmd_download` correctly refuses with exit 2 in the same situation.
**Fix:** In `cmd_report`, treat a missing selection file as a usage error unless the operator explicitly declines:
```python
if selection is None:
    print("error: the selection file does not exist; nothing written", file=sys.stderr)
    return 2
```
Add an explicit `--declined` flag if the "user declined" record is still wanted.

### WR-07: SPK-03 loses all measured data when bf16 is unsupported, and the baseline stage is unprotected

**File:** `experiments/spikes/spike_timm_encoders.py:711-714, 820-845, 1024`
**Issue:**
- `precision_parity` raises `RuntimeError("bf16_unsupported")` after computing the fp16 result. `real()` calls it after `real_path_all_workers`, so the exception unwinds `real()` and `_step` stores `item["real_path"] = None`. The real-path runs (minutes of measured throughput) and the fp16 parity result are discarded and the item becomes BLOCKED, although only bf16 was unavailable.
- `measure_baseline` is called outside any `_step`. `load_encoder`, `encoder_availability` or the extractor can raise, which aborts `run_measurement` after the whole matrix is done, with nothing written (only `WindowRefused`, `SpikePathError` and `ValueError` are handled in `cmd_run`).

**Fix:** Record the bf16 result as BLOCKED inside the parity dict instead of raising, and wrap the baseline:
```python
if torch.cuda.is_bf16_supported():
    result["bf16_vs_fp32"] = precision_entry(...)
else:
    result["bf16_vs_fp32"] = {"honesty_level": "BLOCKED", "blocked_reason": "bf16_unsupported"}
...
baseline_item = {"encoder_id": BASELINE_ENCODER_ID}
_step(baseline_item, "baseline", lambda: baseline_item.update(measure_baseline(ctx)))
results["baseline_resnet"] = baseline_item
```
`recommended_precision` already tolerates a missing `meets_min_0999` through `.get`. Adjust it to the BLOCKED shape.

### WR-08: `PatchCountLimitError` advice and API limits are inconsistent (`max_grid_patches` is unreachable)

**File:** `src/ai/wsi_ai/imaging/patch_extraction.py:211-216`, `src/ai/wsi_ai/imaging/patch_sampling.py:43`, `src/backend/app/schemas/tissue.py:90`, `src/backend/app/services/patch_service.py:98`
**Issue:** The error text tells the caller to "raise {limit_name}". The backend builds `PatchGridConfig(extraction=config, roi=ai_roi)` with the fixed default `max_grid_patches=200_000`, and neither `PatchExtractionParams` nor any route exposes it. A 422 saying "raise max_grid_patches" is therefore not actionable through the API. In addition, `max_patch_count` is accepted up to 1,000,000 (`le=1_000_000`) but can never be reached, because the candidate grid is hard-capped at 200,000 before tissue filtering. The documented range promises something the system rejects.
**Fix:** Either expose `max_grid_patches` in `PatchExtractionParams` with an `le` bound and pass it into `PatchGridConfig`, or make the message API-neutral for the grid case ("restrict the ROI or use a larger stride/footprint") and cap `max_patch_count` at the grid limit. Add a backend test for the grid-limit 422.

## Info

### IN-01: `download` accepts unvalidated numeric arguments and fails late

**File:** `experiments/spikes/spike_gdc_download.py:805-886`
**Issue:** `cmd_select` validates its numeric arguments, but `cmd_download` does not. `--interrupt-at-mib 0` or a negative value raises `ValueError` from `effective_interrupt`, after the network HEAD request, and the `except (DownloadError, httpx.HTTPError, OSError)` clause does not catch it. `--max-total-gib nan` or `inf` makes `Fraction(str(value))` raise `ValueError` before the budget check. A non-dict `download_results.json` makes `results.update` raise `AttributeError`.
**Fix:** Validate at the top of `cmd_download`: `interrupt_at_mib > 0`, finite positive `max_total_gib` and `max_slide_gib`, and `isinstance(results, dict)`. Return exit 2.

### IN-02: Committed JSON provenance is weak (dirty tree, a different commit per file)

**File:** `experiments/benchmarks/*.json` (`git` blocks)
**Issue:** Every spike JSON records `"dirty": true` and a different `commit` (`feda680`, `2758076`, `ca53856`, `6120104`, `96021d1`). The referenced commits therefore do not contain the code that produced the numbers, and a reader cannot reproduce the measurement from the hash. Measured times in `llm_runtime.json` (`expires_at: ...+07:00`) also reveal the operator's time zone, which is harmless but unnecessary.
**Fix:** Note this limitation in `experiments/spikes/README.md`, or record `dirty_files` as a count and a hash of the spike script. Optionally require a clean tree for the final run.

### IN-03: `embed_cold_s` ledger entry has a unit/ID mismatch

**File:** `experiments/spikes/build_estimates_ledger.py:341-350`
**Issue:** The id is `embed_cold_s` and the planning value is "1-3 s", but the unit is `ms` and the measured value is `1783.9`. A consumer who reads the id and the number together gets a thousand-fold error. `weasyprint_render_5p_s` has the same issue (`ms` unit, `_s` id).
**Fix:** Rename the ids to `_ms`, or convert to seconds in the ledger (`unit: "s"`). Update `docs/phase4-report.md` and the README table.

### IN-04: Unused imports in changed or added files

**File:** `experiments/spikes/spike_gdc_download.py:51` (`Iterator`), `experiments/tests/test_spikelib.py:7` (`os`), `src/ai/wsi_ai/imaging/patch_extraction.py:30,31,35` (`math`, `field`, `numpy`), `src/ai/wsi_ai/imaging/patch_sampling.py:15,19` (`Iterator`, `clip_roi_to_bounds`, `validate_roi`), `src/backend/app/api/routes/patches.py:12` (`PatchPreviewInfo`)
**Issue:** Dead imports found by `ruff --select F`.
**Fix:** `ruff check --select F --fix` on those files.

### IN-05: `assert` used as runtime control flow

**File:** `experiments/spikes/spike_embedder_runtime.py:243`, `experiments/spikes/build_estimates_ledger.py:100`
**Issue:** `assert batched is not None` and `assert match is not None` become no-ops under `python -O` and then fail later with an obscure `AttributeError`.
**Fix:** Raise an explicit `RuntimeError` or `ValueError`.

### IN-06: Tests that fail or skip for environmental, not behavioural, reasons

**File:** `experiments/tests/test_spike_pdf_logic.py:70-87`, `experiments/tests/test_estimates_ledger.py:62-63`, `src/backend/tests/test_phase2_real_svs.py:215-248`
**Issue:**
- `test_weasyprint_vi_render_smoke` requires the exact Noto font files at `/usr/share/fonts/truetype/noto` with matching sha256 prefixes. On any other machine it fails (it asserts `REAL-VERIFIED`) instead of skipping.
- The ledger test keeps a stale `pytest.skip("ledger not built yet")` branch. It would silently skip if the file were deleted.
- `test_cmu1_extraction_id_and_fingerprint_unchanged` skips when the CMU-1 mask ID differs, so the ID-stability gate is silently disabled for any other copy or mtime of the slide.

**Fix:**
- Skip the PDF smoke test when the fonts are absent.
- Fail, not skip, when the committed ledger is missing.
- For CMU-1, pin the slide size and hash rather than the mtime-derived mask ID, or emit a loud warning.

### IN-07: Non-ignored env-file variants

**File:** `.gitignore:241-246`
**Issue:** `.env`, `.env.local` (via `*.local`) and `src/backend/.env` are ignored. `src/backend/.env.production`, `.env.staging` and so on are not.
**Fix:** Add `.env.*` and `!.env.example` (and `!src/backend/.env.example`).

### IN-08: `offline_load_ok` ignores the recorded network attempts

**File:** `experiments/spikes/spike_timm_encoders.py:536-550`
**Issue:** `offline_load_ok` is `not random_init`, regardless of `network_attempts_during_load`. A load that succeeded after swallowing a blocked socket (an attempt count above 0, for example a Hugging Face hub retry that falls back to a local file) is still reported as an offline-clean load. The committed JSON shows 0 attempts, so the result is right, but the check is unenforced.
**Fix:** `"offline_load_ok": (not random_init) and attempts["count"] == 0`.

### IN-09: Licence-gate documentation records an exception to its own "never" rule

**File:** `experiments/spikes/README.md` ("Never-rules"), `docs/phase4-report.md` section 9
**Issue:** The code gate is a plain flag value (`--accept-license cc-by-nc-4.0`) that anything can pass. The README says "The executor never supplies `--accept-license`" and then records that the orchestrator ran the fetch with the flag on the user's chat request. The code cannot tell the two cases apart. This is a process note, not a bug.
**Fix:** If the gate is meant to stay a hard stop, require an interactive confirmation (`input()` when stdin is a TTY) or an operator-set environment variable in addition to the flag, so it cannot be passed by automation alone.

---

_Reviewed: 2026-10-11_
_Reviewer: Claude (gsd-code-reviewer)_
_Depth: standard_
