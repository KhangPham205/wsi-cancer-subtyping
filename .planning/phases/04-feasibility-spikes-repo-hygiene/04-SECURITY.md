---
phase: 04
slug: feasibility-spikes-repo-hygiene
status: verified
# threats_open = count of OPEN threats at or above workflow.security_block_on severity (the blocking gate)
threats_open: 0
asvs_level: 1
block_on: high
created: 2026-10-12
---

# Phase 04 — Security

> Per-phase security contract: threat register, accepted risks, and audit trail.
> Register authored at plan time (04-01..04-04 `<threat_model>` blocks); verified by gsd-security-auditor
> against each plan's own mitigation text. SUMMARY `## Threat Flags`: none in all four plans.

---

## Trust Boundaries

| Boundary | Description | Data Crossing |
|----------|-------------|---------------|
| working tree → git history/remote | anything not ignored can be committed and pushed | patient-derived slides, derived artifacts, weights (high) |
| FastAPI process → HTTP client | response bodies leave the process | IDs and numbers only — never host paths (medium) |
| spike CLI args / WSI_* env → filesystem | operator-supplied paths decide where spikes write | local paths (medium) |
| spike results → committed JSON, ledger, ADRs, report | measurement files are committed | identifiers, host details, env values, error text (high) |
| HTTP client → PatchExtractionParams | user-controlled extraction parameters enter geometry code | numeric params (medium) |
| wsi_ai geometry → on-disk manifests and caches | identity strings decide which cached artifacts are reused | extraction IDs (high) |
| pytest real-data tests → data/processed | test runs can write into the real artifact tree | real CMU-1 manifest (high) |
| spike → local Ollama HTTP API (127.0.0.1) | spike drives a system service that can pull multi-GB models and occupy the GPU | synthetic prompts (low) |
| PyPI → shared backend venv | third-party packages installed next to the CUDA stack | code supply chain (high) |
| Hugging Face CDN → local weights dir | pinned encoder weights arrive over the network | model weights, CC-BY-NC licence (medium) |
| GDC API → data/raw/tcga_nsclc | TCGA slides and metadata arrive and must stay local | barcodes, UUIDs, slide files (high) |
| HTML/CSS → WeasyPrint URL fetcher | a renderer can be made to fetch remote or local files | local files / network (medium) |

---

## Threat Register

| Threat ID | Category | Component | Severity | Disposition | Mitigation (evidence) | Status |
|-----------|----------|-----------|----------|-------------|------------------------|--------|
| T-04-01 | Information Disclosure | .gitignore data rules | high | mitigate | Ordered root `data/` block `.gitignore:224-228`; `test_repo_hygiene.py` (29 cases, `check-ignore --no-index`); `git ls-files data/` = `data/raw/README.txt` only. Residual: WR-01 (nested `*/data/` not ignored) — see Residual Warnings | closed |
| T-04-02 | Information Disclosure | PatchExtractionResponse, HealthResponse | medium | mitigate | Path fields removed (`routes/patches.py:21-31`, `schemas/slides.py:25-28`); key-set + no-path tests `test_patch_api.py:9-87`, `test_api_slides.py:17` | closed |
| T-04-03 | Tampering | spike `--out` / local-artifact paths | medium | mitigate | `spikelib.resolve_cli_path` confinement + relative `WSI_*` refusal (`spikelib.py:190-260`), re-confined in `write_result`; `test_spikelib.py` confinement tests | closed |
| T-04-04 | Information Disclosure | committed experiments/benchmarks/*.json | high | mitigate | `write_result` → `sanitize(forbid_internal_ids=True)` before atomic replace (`spikelib.py:640`); `test_benchmark_json_hygiene.py` over every JSON; independent grep of all 7 JSONs clean. Residual: WR-02/WR-03 | closed |
| T-04-05 | Information Disclosure | SanitizeError messages / logs | low | mitigate | Error carries pointer + kind only (`spikelib.py:69-79`); `test_spikelib.py:117-196` | closed |
| T-04-06 | Elevation of Privilege | API process module isolation | low | mitigate | D-41 subprocess guard `test_analysis_api.py:178-200` (no torch/timm/qdrant_client/weasyprint in API `sys.modules`) | closed |
| T-04-07 | Tampering | hygiene test false pass | medium | mitigate | `check-ignore --no-index -q` with exit-code discrimination and `pytest.fail` otherwise (`test_repo_hygiene.py:37-46`) | closed |
| T-04-08 | Information Disclosure | host_snapshot | low | mitigate | Allowlisted fields only (`spikelib.py:349-370`); host/user names rejected by `sanitize`; `test_host_snapshot_excludes_hostname_and_user` | closed |
| T-04-30 | Tampering | PatchExtractionParams.mpp_tolerance | medium | mitigate | `Field(ge=0.0, le=0.10)` (`schemas/tissue.py:92`) + `__post_init__` bound; `test_invalid_tolerance_raises`, `test_mpp_tolerance_out_of_range_is_422` | closed |
| T-04-31 | Denial of Service | `_grid_positions` / accepted count | medium | mitigate | `PatchCountLimitError` instead of truncation → 422 `patch_count_limit_exceeded` (`patch_sampling.py`, `errors.py:79-81`); `test_candidate_cap_raises`, `test_extract_patch_count_limit_is_422`. Residual: WR-08 (usability) | closed |
| T-04-32 | Tampering | extraction identity / real CMU-1 manifest | high | mitigate | Conditional `\|mpt=` identity (`patch_extraction.py:111-130`); golden IDs incl. `ext_8517d0cebf0b6e74`; tmp-processed gate `test_phase2_real_svs.py:210-248`; real manifest fingerprint `a66ef456…33da`, patch_count 4524 unchanged | closed |
| T-04-33 | Information Disclosure | new response fields and error details | low | mitigate | Numeric/bool fields only; `test_no_filesystem_paths_in_phase2_json_responses` | closed |
| T-04-34 | Repudiation | backend vs batch IDs diverge silently | low | mitigate | `prepare_features.py:74-79` passes `mpp_tolerance_applied`; `test_prepare_manifest_id_consistent_under_tolerance` | closed |
| T-04-SC | Tampering | pip install of timm / qdrant-client / weasyprint (+ huggingface_hub, safetensors, httpx2) | high | mitigate | Dry-run report (28 additive pkgs, stack absent); blocking-human approval ("approved", 2026-10-11); `constraints-spikes.txt` + `test_spike_constraints.py`; post-install versions unchanged; D-41 guard | closed |
| T-04-10 | Elevation of Privilege | ollamalib | medium | mitigate | `ALLOWED_PATHS` checked before any request, no pull method (`ollamalib.py:24-34,143`); `test_ollamalib_never_calls_pull` | closed |
| T-04-11 | Repudiation | ADR-29 / locked decision D2 | high | mitigate | ADR-29 stayed Proposed until the user's Task 9 reply; status change only in `81aeb2f` ("Accepted (user, 2026-10-11) — amended", D2 kept); JSON verdict unedited (`fallback`) | closed |
| T-04-12 | Information Disclosure | ollama_env, error_head, notes in committed JSON | medium | mitigate | `redact_env`, `safe_error_head`, sanitize-at-write; committed `ollama_env` = `{}`, fixed `error_head`. Residual: WR-02 | closed |
| T-04-13 | Denial of Service | desktop RAM/GPU during measurement | medium | mitigate | Preflight refuse (GPU > 1024 MiB non-Ollama, MemAvailable < 3.5 GiB; CPU-only guard 6.5 GiB) → exit 3, nothing written; ResourceSampler; unload after each spike | closed |
| T-04-14 | Tampering | measured model identity | medium | mitigate | Digest compared with the pin → BLOCKED unless `--allow-digest-mismatch` (recorded); `digest_match: true`, ADR-29 pins the measured digest | closed |
| T-04-15 | Denial of Service | unloading the user's own Ollama models | low | accept | Accepted risk AR-04-01 (unloaded tags named in JSON notes; 0 models unloaded in all runs) | closed |
| T-04-16 | Spoofing | `--ollama-url` pointing to a non-local server | low | accept | Accepted risk AR-04-02 (default 127.0.0.1; synthetic prompts only) | closed |
| T-04-20 | Information Disclosure | gdc_download.json, ledger, phase4-report.md | high | mitigate | Role labels only (`A_j2k`, `B_jpeg40x`); selection map git-ignored; sanitize at write; barcode/UUID grep over committed JSON + docs clean | closed |
| T-04-21 | Tampering | downloaded slides and weights | medium | mitigate | `os.replace` only after md5 + size (+ Content-MD5 not mismatched) (`spike_gdc_download.py:599-616`); weights sha256 + size before replace (`spike_timm_encoders.py:209-226`); independent re-hash of both weights and both slides matched | closed |
| T-04-22 | Information Disclosure | WeasyPrint resource fetching | medium | mitigate | `URLFetcher(allowed_protocols=["data"])` passed to the render (`spike_weasyprint_vi.py:246`); `refused_count == 2` asserted. Residual: WR-04 (https-probe evidence is weak; report §7 over-claims) | closed |
| T-04-23 | Repudiation | CC-BY-NC licence acceptance | high | mitigate | Gate exits 3 before any network call without the exact flag (`spike_timm_encoders.py:277-279`; `test_fetch_refuses_nc_without_accept_license_before_network`); no LICENSE_ACCEPTED.json. Deviation in form (orchestrator typed the flag at the user's instruction) ratified explicitly by the user on 2026-10-12 — see Deviation Record | closed |
| T-04-24 | Denial of Service | local disk | medium | mitigate | `budget_ok` (total ≤ 2.5 GiB, free ≥ size × 1.1, inclusive integer math) + `max_slide_ok` before any HTTP client; tests in `test_spike_gdc_logic.py`. Residual: WR-05 | closed |
| T-04-25 | Information Disclosure | running app listing TCGA display names | medium | mitigate | Operator rule (no manual backend/UI against `data/raw` while spike slides exist, until Phase 6 D-49) in `experiments/spikes/README.md` and `phase4-report.md`; Playwright uses a tmp data dir. Process control only — compliance not machine-checkable | closed |
| T-04-26 | Elevation of Privilege | torch in the PDF child | low | mitigate | `torch_imported_in_child` recorded and asserted false (`test_spike_pdf_logic.py:80`); committed value `false` | closed |
| T-04-27 | Repudiation | ADR statuses | medium | mitigate | Statuses changed only in `81aeb2f`, after the Task 9 reply recorded in 04-04-SUMMARY and phase4-report.md | closed |

*Status: open · closed · open — below high threshold (non-blocking)*
*Severity: critical > high > medium > low — only open threats at or above workflow.security_block_on count toward threats_open*
*Disposition: mitigate (implementation required) · accept (documented risk) · transfer (third-party)*

---

## Deviation Record

| Threat | Planned | Actual | Ratification |
|--------|---------|--------|--------------|
| T-04-23 | The user types `fetch --accept-license cc-by-nc-4.0` (04-04 Task 3; "the executor never types this flag for you") | The user replied "fetched", then "you fetch for me"; on that instruction the orchestrator ran the fetch at 2026-10-11T15:04:59Z (exit 0, both pins verified). Recorded in 04-04-SUMMARY (deviation 3), `experiments/spikes/README.md`, `docs/phase4-report.md`, ADR-31 | 2026-10-12: asked "Do you ratify accepting the CC-BY-NC-4.0 licence for the ConvNeXtV2-T weights, for strictly non-commercial course use?", the user selected "Yes, I accept CC-BY-NC-4.0" |

---

## Accepted Risks Log

| Risk ID | Threat Ref | Rationale | Accepted By | Date |
|---------|------------|-----------|-------------|------|
| AR-04-01 | T-04-15 | Spikes may unload models already resident in the user's Ollama to open a clean measurement window; every unloaded tag is named in the JSON notes / `preflight.models_unloaded_before`, and the timm spike refuses unless `--unload-ollama` is passed. Observed: 0 models unloaded in all Phase 4 runs. | User (04-03 plan threat register, `accept` disposition; README approval item 5) | 2026-10-12 |
| AR-04-02 | T-04-16 | `--ollama-url` is unvalidated and could target a non-local server; default is `http://127.0.0.1:11434`, the scripts are operator-run, and only synthetic prompts are sent. | User (04-03 plan threat register, `accept` disposition) | 2026-10-12 |

*Accepted risks do not resurface in future audit runs.*

---

## Residual Warnings (non-blocking, from 04-REVIEW.md)

| Ref | Threat | Issue | Suggested fix |
|-----|--------|-------|---------------|
| WR-01 | T-04-01 | Root-anchored `/data/*` no longer ignores nested `src/backend/data/…`, `src/ai/data/…`, `experiments/data/…`; a relative `WSI_*` path set from `src/backend` plus `git add -A` would leak. No such directory exists today; defaults resolve to the root `data/` | Add nested ignore rules (e.g. `**/data/*`) and nested cases to `test_repo_hygiene.py` `DATA_ARTIFACTS` |
| WR-02 | T-04-04, T-04-12 | `PATH_LIKE` misses mid-string absolute paths, lower-case barcodes and IPs | Broaden the sanitizer patterns; add tests |
| WR-03 | T-04-04 | NaN/Infinity pass `sanitize` and serialize as invalid JSON | `json.dumps(..., allow_nan=False)` and reject non-finite floats |
| WR-04 | T-04-22 | The https probe counts as refused on any log line containing the host (a DNS failure qualifies); `decide()` ignores the control result; `phase4-report.md` §7 over-claims | Harden the probe (local HTTP server control), consult the control in `decide()`, soften the report |
| WR-05 | T-04-24 | Resume / restart / ignored-Range streams have no byte cap tied to the declared size | Pass `limit_bytes` = declared size on every `write_stream` path |
| IN-09 | T-04-23 | The licence gate cannot distinguish a user-typed flag from an automation-typed one | Optionally require an interactive TTY confirmation or a separate env var in addition to the flag |

---

## Security Audit Trail

| Audit Date | Threats Total | Closed | Open | Run By |
|------------|---------------|--------|------|--------|
| 2026-10-12 | 29 | 29 | 0 | gsd-security-auditor (static + read-only checks; pytest invocation was denied to the auditor — passing suites taken from the orchestrator post-wave gate and 04-VERIFICATION.md) + orchestrator (T-04-23 ratification, accepted-risks log) |

---

## Sign-Off

- [x] All threats have a disposition (mitigate / accept / transfer)
- [x] Accepted risks documented in Accepted Risks Log
- [x] `threats_open: 0` confirmed
- [x] `status: verified` set in frontmatter

**Approval:** verified 2026-10-12
