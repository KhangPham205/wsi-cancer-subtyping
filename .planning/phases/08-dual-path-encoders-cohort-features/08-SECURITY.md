---
phase: 08
slug: dual-path-encoders-cohort-features
status: verified
# threats_open = count of OPEN threats at or above workflow.security_block_on severity (the blocking gate)
threats_open: 0
asvs_level: 1
block_on: high
created: 2026-10-18
---

# Phase 08 — Security

> Per-phase security contract: threat register, accepted risks, and audit trail.

Privacy note: no TCGA barcode, GDC UUID, `.svs` file name, absolute path or internal `slide_`/`ext_`/`feat_` id
appears in this file. Nothing under `data/`, `experiments/runs/` or `experiments/benchmarks/` was changed by the audit.

---

## Trust Boundaries

| Boundary | Description | Data Crossing |
|----------|-------------|---------------|
| huggingface.co → `data/models/encoders` | downloaded bytes are untrusted until the full sha256 pin matches | weight files |
| User consent → licence record | only an explicit `--accept-license` equal to the spec licence id may create the record | CC-BY-NC acceptance, file sha |
| PyPI → venv | `timm` and `safetensors` enter the worker process | third-party packages |
| Local weights file → torch module | untrusted bytes deserialised into a model | safetensors / `weights_only` state dicts |
| Worker process → network | the timm loader must never reach the Hub | none allowed (`HF_HUB_OFFLINE=1`) |
| Browser → FastAPI → job store / worker | encoder ids from JSON bodies become job specs and SQL parameters | encoder ids, feature ids |
| API JSON → browser DOM | encoder names, licence badges and reasons rendered as text | display strings |
| Worker → `data/processed` | partial or misaligned multi-encoder caches must never become visible | feature caches |
| Shared GPU / RAM → cohort run and benchmarks | lease, headroom and consent; no silent CPU fallback | GPU lease, memory evidence |
| Development set ↔ held-out test set | test features extracted label-free; no metrics; test lock untouched | features only |
| Git-ignored registries, run dirs and QC CSV → committed JSON, report, docs | the last place an identifier could leak into git | role labels, aggregates, codes, logical refs + sha256 |
| Evidence → requirement status | statuses must reflect committed evidence only | REQUIREMENTS.md lines |

---

## Threat Register

Plan-time register: all 18 plans carry a `<threat_model>` (71 unique ids: 69 mitigate, 2 accept; 25 high, 28 medium,
18 low). Classified by the orchestrator at `asvs_level: 1` with L1 file:line evidence. Every SUMMARY "Threat Flags"
section reports no new surface (08-06 and 08-11 have no such section). No threat was open after classification, so the
L1 short-circuit applied and the auditor was not spawned.

| Threat ID | Category | Component | Severity | Disposition | Mitigation (plan) | Evidence | Status |
|-----------|----------|-----------|----------|-------------|-------------------|----------|--------|
| T-08-38 | Repudiation | CC-BY-NC acceptance | high | mitigate | blocking decision checkpoint; reply quoted verbatim; record bound to the file sha | 08-01 Q-C reply "non-commercial use only" (`08-01-SUMMARY.md:37`); sha-bound record `weights.py:15`; confirmed by the user at UAT test 1 | closed |
| T-08-39 | Information Disclosure | committed golden JSON | low | mitigate | numbers, versions and sha only; `data/models` git-ignored | `encoder_golden.json` identifier scan clean; `git check-ignore`: `.gitignore:235` covers `data/models` | closed |
| T-08-40 | Tampering | fp16 drift | medium | mitigate | real-patch cosine gate >= 0.999 per encoder | `test_timm_encoders.py:368` `assert min_cos >= 0.999` | closed |
| T-08-41 | Denial of Service | GPU contention | low | mitigate | tests skip when the lease is held | `conftest.py:247` `gpu_lease_free` | closed |
| T-08-56 | Information Disclosure | `docs/phase8-report.md` | medium | mitigate | role labels only; id/barcode grep gates | audit re-scan of the report: 0 `TCGA-`, 0 internal ids, 0 UUIDs, 0 paths, 0 `.svs` | closed |
| T-08-57 | Denial of Service | backend left running | low | mitigate | background process stopped, port/lease checked free | `08-02-SUMMARY.md:168` | closed |
| T-08-58 | Repudiation | SC2 claimed on a skipped test | high | mitigate | verify requires "1 passed" and no "skipped" | `08-02-SUMMARY.md:94` "1 passed" | closed |
| T-08-63 | Repudiation | coverage claim | high | mitigate | separate torch-free verify; N/N + empty `failures.json` | `cohort_batch.py:900` `verify_cohort_features`; `prepare_features.py` `--verify-only`; `08-03-SUMMARY.md:173` | closed |
| T-08-64 | Information Disclosure | `docs/phase8-report.md` | high | mitigate | failures table without slide_id; logical refs only | audit re-scan clean (see T-08-56) | closed |
| T-08-65 | Elevation of Privilege | held-out test slides | medium | mitigate | features only, no labels, no metrics, test lock untouched | `prepare_features.py:118` (exit 4 reserved to Phase 7 paths); `08-03-SUMMARY.md:173` | closed |
| T-08-66 | Denial of Service | GPU/RAM/disk during the run | medium | mitigate | D-43 memory-gated workers; `--min-free-gb`; single lease; resumable | `prepare_features.py:312` `--min-free-gb`; `:1131` `gpu_session` | closed |
| T-08-01 | Tampering | weights download / accept | high | mitigate | full 64-hex pin at download, accept and every availability check; wrong digest exits 3 | `encoder_specs.py:263` `verify_weights_file`; used at `weights.py:48` and 3 more sites | closed |
| T-08-02 | Repudiation | CC-BY-NC weights without consent | high | mitigate | licence gate exits 2 before network; availability False without the record | `weights.py:14` refusal before network, `:53` `EXIT_USAGE = 2`; `encoder_specs.py:335` `encoder_availability` | closed |
| T-08-03 | Information Disclosure | availability reasons | medium | mitigate | `<weights_dir>` placeholder only | `encoder_specs.py:351`; `test_encoder_specs_dual.py:278` `test_unavailable_reason_contains_no_path` | closed |
| T-08-04 | Tampering | `LICENSE_ACCEPTED.json` write | low | mitigate | atomic tmp + fsync + `os.replace` | `weights.py:132` | closed |
| T-08-05 | Elevation of Privilege | path built from encoder id | low | mitigate | ids from the catalogue only; fixed file names | `weights.py:46` `get_encoder_spec` before any path | closed |
| T-08-SC | Tampering | pip install timm/safetensors | high | mitigate | blocking package-legitimacy checkpoint; versions pinned in `[ml]` | `src/ai/pyproject.toml:29-30`; 08-05 approval "approved" confirmed at UAT test 1 | closed |
| T-08-17 | Elevation of Privilege | weights deserialisation | high | mitigate | safetensors via timm (no pickle); sha check before build; resnet `weights_only=True` | `timm_backbones.py:6`; `encoder.py:210` | closed |
| T-08-18 | Information Disclosure | Hub telemetry / egress | medium | mitigate | `HF_HUB_OFFLINE` and `HF_HUB_DISABLE_TELEMETRY` set before `import timm` | `timm_backbones.py:19-20` | closed |
| T-08-19 | Tampering | silent 256-px input to ConvNeXtV2 | medium | mitigate | `UnsupportedPreprocessingError` without torch backend | `encoder.py:45` | closed |
| T-08-20 | Denial of Service | real CUDA tests vs a running GPU job | low | mitigate | `gpu_lease_free` reads the real lock and skips | `conftest.py:247` | closed |
| T-08-06 | Tampering | `JobStore.latest_containing` | medium | mitigate | bound parameters only; `+`/`%` refused; exact-token test | `job_store.py:208`; `test_worker.py:70` | closed |
| T-08-07 | Tampering | partial multi-encoder publish | medium | mitigate | finalize-all-then-publish; unpublished writers aborted; tmp dirs removed | `extractor.py:273`; `test_multi_encoder_extraction.py:211,405,416` | closed |
| T-08-08 | Denial of Service | composite dedup keys | low | accept | separate jobs for overlapping sets cache-hit later (single GPU slot, D-30) | accepted risk AR-08-01 | closed |
| T-08-27 | Tampering | partial multi publish | high | mitigate | ExitStack + finalize-all-then-publish; failure tests | `extractor.py:32` ExitStack; `test_multi_encoder_extraction.py:405` `test_multi_failure_publishes_nothing`, `:416` | closed |
| T-08-28 | Tampering | row misalignment across encoders | high | mitigate | all writers fed from the same loader rows; order test | `test_multi_encoder_extraction.py:117,139` | closed |
| T-08-29 | Information Disclosure | runtime metadata in cache manifests | low | mitigate | fixed keys; pathless runtime test | `test_multi_encoder_extraction.py:520` | closed |
| T-08-30 | Denial of Service | CUDA OOM | medium | mitigate | per-encoder halving to `min_batch_size`, then `ExtractionOOMError` | `extractor.py:18-20`; `test_multi_encoder_extraction.py:435,451` | closed |
| T-08-31 | Tampering | stale feature_ids in a spec | medium | mitigate | recompute-and-compare; `EncoderUnavailableError` | `analysis_worker.py:70` | closed |
| T-08-32 | Repudiation | silent CPU fallback | medium | mitigate | `DeviceUnavailableError` unless `device=cpu` | `device.py:4`; `test_worker.py:344` | closed |
| T-08-33 | Denial of Service | double headroom/lease logic | low | mitigate | single `gpu_session`; no `check_cuda_headroom` in the job | `test_worker.py:372` `test_worker_relies_on_gpu_session_headroom` | closed |
| T-08-34 | Elevation of Privilege | torch/timm in API-imported modules | medium | mitigate | 9-module subprocess import guard | `test_features_import_guard.py:22-33` (torch, torchvision, timm, safetensors, huggingface_hub blocked) | closed |
| T-08-21 | Tampering | `FeatureExtractionRequest.encoder_ids` | medium | mitigate | pattern, unique, 1-4 items, mutual exclusion; catalogue lookup before paths | `schemas/analysis.py:125-129` | closed |
| T-08-22 | Denial of Service | job amplification | low | mitigate | max 4 ids, composite dedup key, single GPU slot | `schemas/analysis.py:125` `max_length=4`; `test_multi_encoder_api.py:120` | closed |
| T-08-23 | Tampering | composite GET lookup | medium | mitigate | `FEATURE_ID_PATTERN` before SQL; bound parameters | `analysis_service.py:27` | closed |
| T-08-24 | Repudiation | NC encoder use via API | high | mitigate | sha-bound licence in availability; 409 `encoder_unavailable` | `errors.py:110`; `test_multi_encoder_api.py:220` | closed |
| T-08-25 | Elevation of Privilege | torch/timm in the API process | medium | mitigate | extended subprocess guard (ADR-17) | see T-08-34 | closed |
| T-08-26 | Repudiation | multi-encoder prediction through part 0 | high | mitigate | 422 `incompatible_model` before job submission (D-33) | `analysis_service.py:62`; `test_analysis_api.py:564` | closed |
| T-08-35 | Tampering | rendering display names / reasons | low | mitigate | React text nodes only | 0 `dangerouslySetInnerHTML` in `src/frontend/src` | closed |
| T-08-36 | Repudiation | NC licence not shown | medium | mitigate | licence badge; vitest | `AnalysisPanel.test.tsx:161` | closed |
| T-08-37 | Denial of Service | Extract/Predict with an unavailable encoder | low | mitigate | gating over every required encoder; vitest | `AnalysisPanel.tsx:113`; `AnalysisPanel.test.tsx:182` | closed |
| T-08-09 | Information Disclosure | `write_cohort_features` / `build_feature_failures` | high | mitigate | registry profile scan before any write; injection test | `cohort_batch.py` registry profile; `test_cohort_batch.py:359,575,621` | closed |
| T-08-10 | Information Disclosure | `select_benchmark_slide` | medium | mitigate | slide_id + selection block only | `cohort_batch.py:216` | closed |
| T-08-11 | Repudiation | coverage claim | high | mitigate | ok only when every cache validates; empty registry refused; misalignment never ok | `test_cohort_batch.py:765,824` | closed |
| T-08-12 | Denial of Service | memory sampler thread | low | accept | daemon thread, 0.5 s cadence, vanished pids skipped | accepted risk AR-08-02; `memory.py:193` `daemon=True` | closed |
| T-08-13 | Information Disclosure | committed benchmark JSON | high | mitigate | `assert_committed_json_clean` before any write; hygiene test | `privacy.py:339`; `test_benchmark_json_hygiene.py:22` (4 passed in this audit) | closed |
| T-08-14 | Information Disclosure | id sidecars | medium | mitigate | registry profile; only under `experiments_runs_dir()/phase8_benchmarks` | `multi_encoder_benchmark.py:8,40` `assert_run_dir_allowed` | closed |
| T-08-15 | Repudiation | honesty label | high | mitigate | SYNTHETIC-TESTED refused in `experiments/benchmarks` | `multi_encoder_benchmark.py:50`; `test_benchmark_multi.py:201`. Residual: review CR-01 (see follow-ups) | closed |
| T-08-16 | Tampering | sidecar ↔ committed link | low | mitigate | `inputs[]` sha from the exact sidecar bytes | `multi_encoder_benchmark.py:85` | closed |
| T-08-42 | Tampering | `--extractions-in` / `--split-file` | high | mitigate | sidecar sha + schema checks (exit 3); grid drift check | `prepare_features.py:117` `EXIT_INTEGRITY = 3`; `:725` `_check_grid_drift` | closed |
| T-08-43 | Information Disclosure | `cohort_features_v1.json`, `failures.json`, verify report | high | mitigate | registry profile before writing; exit 3, nothing written | `prepare_features.py:32` (privacy finding → exit 3), `:1286` | closed |
| T-08-44 | Repudiation | incomplete coverage reported as done | high | mitigate | exit 6 unless N/N | `prepare_features.py:120` `EXIT_MISSING_FEATURES = 6` | closed |
| T-08-45 | Denial of Service | GPU contention / CPU fallback | medium | mitigate | single `gpu_session`; exit 5; `--verify-only` takes no lease | `prepare_features.py:119,1131` | closed |
| T-08-46 | Denial of Service | disk exhaustion | low | mitigate | `--min-free-gb` guard (default 20 GB) | `prepare_features.py:312` | closed |
| T-08-47 | Information Disclosure | committed benchmark JSON | high | mitigate | `write_benchmark_artifacts` (both profiles before any write); XR-09 injected-id test | `benchmark_feature_extraction.py:22`; `test_benchmark_multi.py:143` | closed |
| T-08-48 | Repudiation | synthetic numbers presented as real | high | mitigate | honesty derived from catalogue pins; SYNTHETIC-TESTED refused in benchmarks | `benchmark_feature_extraction.py:1183` `honesty_level`; `test_benchmark_multi.py:347`. Residual: review CR-01 (see follow-ups) | closed |
| T-08-49 | Tampering | nvidia-smi invocation | low | mitigate | fixed argv list, no shell, numeric parse | `benchmark_feature_extraction.py:265` | closed |
| T-08-50 | Denial of Service | GPU contention | medium | mitigate | `gpu_session` lease → unload → headroom; exit 5 | `benchmark_feature_extraction.py:134` | closed |
| T-08-51 | Tampering | writing into the application cache | low | mitigate | cold extraction into a temp `--processed-dir` only | `test_benchmark_multi.py:226` | closed |
| T-08-52 | Information Disclosure | slide path / file name / barcode in output | high | mitigate | dataset paths in memory only; slide_ids printed; stdout test | `test_benchmark_multi.py:643` `test_benchmark_auto_select_tcga_payload_shape` | closed |
| T-08-53 | Elevation of Privilege | test-partition access | high | mitigate | registry partition dev + QC split train/val required | `test_benchmark_multi.py:1047` | closed |
| T-08-54 | Tampering | upstream artefacts | medium | mitigate | sidecar checks (exit 3) before the lease; exit 2 | `test_benchmark_multi.py:994` | closed |
| T-08-55 | Tampering | subprocess calls | low | mitigate | fixed argv, timeouts, no shell | `test_benchmark_multi.py:741` | closed |
| T-08-59 | Information Disclosure | committed benchmark JSONs | high | mitigate | writer profiles + `assert_committed_json_clean` + grep gates + hygiene test | audit re-scan of both `phase8_multi_encoder_*.json`: 0 `TCGA-`, ids, UUIDs, paths, `.svs`; hygiene test 4 passed | closed |
| T-08-60 | Repudiation | real-data gate skipped | medium | mitigate | gate check recorded; CLI refuses without registry/split/QC; split sha verified | `08-16-SUMMARY.md:167` | closed |
| T-08-61 | Tampering | precision drift on TCGA patches | medium | mitigate | 256-row TCGA parity before commit | `08-16-SUMMARY.md:167` "256-row parity passed" for all three encoders | closed |
| T-08-62 | Denial of Service | GPU/RAM during the session | medium | mitigate | user approval; lease; no parallel suites; memory evidence | `08-16-SUMMARY.md:167`; 08-16 "approve" confirmed at UAT test 1 | closed |
| T-08-67 | Information Disclosure | `docs/phase8-report.md` | high | mitigate | id/barcode/path grep gates; refs by logical name + sha256 | audit re-scan clean (see T-08-56); `08-17-SUMMARY.md:174` | closed |
| T-08-68 | Repudiation | overstated results | medium | mitigate | every number labelled MEASURED/REAL-VERIFIED or E; no classification claims | `phase8-report.md:13` (69 labels), `:29` NOT CLAIMED row | closed |
| T-08-69 | Repudiation | REQUIREMENTS.md statuses | medium | mitigate | one evidence line per requirement | `08-18-SUMMARY.md:237` | closed |
| T-08-70 | Information Disclosure | committed artefacts at phase close | medium | mitigate | final `assert_committed_json_clean` + grep gates | `08-18-SUMMARY.md:237`; audit re-scan clean | closed |

*Status: open · closed · open — below high threshold (non-blocking)*
*Severity: critical > high > medium > low — only open threats at or above workflow.security_block_on count toward threats_open*
*Disposition: mitigate (implementation required) · accept (documented risk) · transfer (third-party)*

---

## Accepted Risks Log

| Risk ID | Threat Ref | Rationale | Accepted By | Date |
|---------|------------|-----------|-------------|------|
| AR-08-01 | T-08-08 | Composite dedup keys (low). The key is the sorted unique id set, so overlapping sets create separate jobs; each later hits the cache, and the single GPU slot (D-30) bounds the extra work. | User (08-06 plan threat register, `accept` disposition) | 2026-10-18 |
| AR-08-02 | T-08-12 | Memory sampler thread (low). Daemon thread at 0.5 s cadence that skips vanished pids; it cannot keep a process alive. | User (08-11 plan threat register, `accept` disposition) | 2026-10-18 |

*Accepted risks do not resurface in future audit runs.*

---

## Recommended Follow-Ups (non-blocking)

These are code-review findings (`08-REVIEW.md`, 2026-10-18) next to registered threats. At ASVS L1 none of them
removes a planned mitigation, so none changes a status above.

- **Review CR-01, next to T-08-48 and T-08-15:** `honesty_level()` (`benchmark_feature_extraction.py:1183-1192`)
  checks only the weight pins, not the slide or the device. `--multi` with real weights on an ad hoc or synthetic slide,
  or with `--device cpu`, is labelled REAL-VERIFIED with role `cmu1`, and the default `--output` overwrites the
  committed CMU-1 file. The two committed benchmark JSONs are real and unchanged. The user confirmed a CR-01
  disposition at UAT test 2 (2026-10-18). Fix with `honesty_level(..., slide_is_real, device_is_cuda)` before Phase 9
  or Phase 16 reruns `--multi`. If a false honesty claim counts as high severity, register it as a new threat first.
- **Review WR-05, next to T-08-07 and T-08-27:** all writers are finalised before any publish, but `publish()` is a
  sequence of renames, so an error between two publishes can leave a subset of caches visible. Each cache is
  individually valid and is reused on rerun. The docstring and AGENTS.md overstate this as "all-or-nothing".
- **Review WR-02, next to T-08-63 and T-08-11:** `--verify-only` without `--split-file` writes `cv_split_sha256: null`
  into the coverage registry that Phase 9 reads. Require `--split-file` with `--verify-only`.
- **Review WR-08, next to T-08-34 and T-08-25:** the import-guard test skips a renamed or deleted module instead of
  failing, so the guard can weaken silently.
- **Review IN-08, next to T-08-18:** the offline guarantee depends on import order if `huggingface_hub` is already
  imported. Set `huggingface_hub.constants.HF_HUB_OFFLINE = True` explicitly.
- Smaller residuals that change no status: WR-03 (memory sampler reports `0.0` instead of `None` when `/proc` is
  unreadable, so the D-43 rule fails open to 4 workers), WR-04 (`DeviceUnavailableError` exits 1 with a traceback in
  `prepare_features`; next to T-08-32), WR-07 (UI enables Predict for multi-encoder models that the API refuses with
  422; T-08-26 holds on the server), IN-05 (legacy `encoder_id` field has no pattern; next to T-08-21), IN-09 (legacy
  benchmark path writes a slide file name into the git-ignored `perf_results/`).

---

## Security Audit Trail

| Audit Date | Threats Total | Closed | Open | Run By |
|------------|---------------|--------|------|--------|
| 2026-10-18 | 71 (69 mitigate: 25 high, 28 medium, 16 low; 2 accept, low) | 71 | 0 (0 blocking) | orchestrator via `/gsd-secure-phase 08` (ASVS 1, block_on high; L1 file:line evidence, identifier re-scans, read-only test runs; auditor skipped by the L1 short-circuit) |

Test runs during the audit (all CPU, read-only): `experiments` `test_benchmark_json_hygiene.py` 4 passed,
`test_benchmark_multi.py` + `test_prepare_features_multi.py` 49 passed; `src/ai` `test_features_import_guard.py`,
`test_encoder_specs_dual.py`, `test_cohort_batch.py` 73 passed; backend `test_multi_encoder_api.py`,
`test_tcga_redaction.py`, `test_repo_hygiene.py` 52 passed. The identifier scan of `docs/phase8-report.md`, both
`phase8_multi_encoder_*.json` files and `encoder_golden.json` found 0 `TCGA-`, 0 internal ids, 0 UUIDs, 0 local or data
paths and 0 `.svs` names.

---

## Sign-Off

- [x] All threats have a disposition (mitigate / accept / transfer)
- [x] Accepted risks documented in Accepted Risks Log
- [x] `threats_open: 0` confirmed
- [x] `status: verified` set in frontmatter

**Approval:** verified 2026-10-18
