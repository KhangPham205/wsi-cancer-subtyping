---
phase: "06"
slug: "tcga-nsclc-cohort-acquisition-qc"
# status lifecycle: draft (seeded by plan-phase) → validated (set by validate-phase §6)
# audit-milestone §5.5 distinguishes NOT-VALIDATED (draft) from PARTIAL (validated + nyquist_compliant: false) (#2117)
status: draft
nyquist_compliant: false
wave_0_complete: false
created: "2026-10-12"
---

# Phase 06 — Validation Strategy

> Per-phase validation contract for feedback sampling during execution.
> Source: `06-RESEARCH.md` § Validation Architecture (test files and names fixed in `06-CONTEXT.md` Plan Breakdown and Exit Checklist; **(R+)** = research-recommended additions, corrections C1–C9 in `06-RESEARCH.md` § Corrections to CONTEXT premises).

---

## Test Infrastructure

| Property | Value |
|----------|-------|
| **Framework** | pytest 9.1.1, three suites: wsi_ai (`src/ai`), backend (`src/backend`), experiments (`experiments/`); vitest / Playwright as no-regression gates only (06-03 final verify) |
| **Config file** | `src/ai/pyproject.toml` (`testpaths=["tests"]`, `addopts="-ra -q"`); `src/backend/pyproject.toml`; `experiments/pytest.ini` + `experiments/conftest.py` (autouse `_isolate_wsi_env`); `experiments/tests/conftest.py` already exists (Phase 4) — 06-01 **modifies** it to put `src/ai/tests` on `sys.path` (C8) |
| **Quick run command** | `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest tests/test_privacy.py tests/test_datasets_*.py -q` |
| **Full suite command** | `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest -q` · `cd "$REPO/src/backend" && .venv/bin/python -m pytest -q` · `cd "$REPO/experiments" && ../src/backend/.venv/bin/python -m pytest tests -q` |
| **Estimated runtime** | targeted task files < 30 s each; full suites ≈ 4 min (src/ai 47 s, experiments 110 s, backend 76 s; measured 2026-10-12) |

**Isolation caveat:** `_isolate_wsi_env` sets `WSI_JOBS_DIR`, `WSI_EVAL_LOCKS_DIR`, `WSI_SPLITS_DIR`, `WSI_EXPERIMENTS_RUNS_DIR` and `WSI_OLLAMA_HOST` only — **not** `WSI_DATA_DIR`. Every Phase 6 CLI test passes `--data-dir` / `WSI_DATA_DIR` explicitly (absolute tmp path). Canonical-layout guard tests set `WSI_REPO_ROOT` to a tmp skeleton (`src/ai/wsi_ai/`, `experiments/`), never the real repo.

---

## Sampling Rate

- **After every task commit:** run that task's new/targeted test files (< 30 s each) plus `src/ai/tests/test_datasets_torch_free.py`
- **After every plan wave:** the three full suites (≈ 4 min) — required, because 06-01 touches `slide_identity`, `slide_registry` and `pyproject.toml`, which every suite imports
- **Before `/gsd-verify-work`:** all suites green, plus `cd "$REPO/src/frontend" && npx vitest run && npx playwright test` as a no-regression gate; `test_datasets_modules_import_no_heavy_deps` and the torch-free API test green; then the real-data sequence freeze → frame → probe → draw → verify → fetch → qc → finalize → verify, ending with `build_selection.py verify` exit 0 and the loader-acceptance one-liner from `06-CONTEXT.md`
- **Network:** per the research test map, unit tests use `httpx.MockTransport` (streamed through `httpx.ByteStream` or a generator — `content=bytes` makes `iter_raw()` raise `StreamConsumed`) and CLI tests run against the stdlib fake GDC server. The live GDC API is touched only by the user-approved real-data steps listed under Manual-Only
- **Max feedback latency:** 30 seconds (targeted task files)

---

## Per-Task Verification Map

Requirement-level map. Plan and wave columns are bound to the 22 PLAN.md files (11 waves; ROADMAP Phase 6 plan list), which split the three `06-CONTEXT.md` plans by context budget and checkpoint.

| Req / Finding | Plan | Wave | Threat Ref | Test Type | Automated Command | File Exists | Status |
|---------------|------|------|------------|-----------|-------------------|-------------|--------|
| DATA-01 client, filters, pagination, release parse, label/exclusion rules, annotations, safe identifiers | 06-06, 06-07, 06-08 | 2–3 | unsafe `file_name`/`file_id` (path traversal) | unit (`MockTransport`) | `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest -q tests/test_datasets_gdc.py tests/test_datasets_selection.py` | ❌ W0 | ⬜ pending |
| DATA-01 (R+ C1/C2) slide resolution by `file_name.startswith(slide_submitter_id + ".")`, DX1 vs DX10, real DR46 annotation spellings, "unacceptable" ≠ "acceptable" | 06-07, 06-08 | 2–3 | — | unit | `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest -q tests/test_datasets_gdc.py tests/test_datasets_selection.py` | ❌ W0 | ⬜ pending |
| DATA-01 institution normalisation and `site_id` (R+ C9 representative name, slug truncation, mandatory aliases) | 06-06 | 2 | — | unit | `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest -q tests/test_datasets_institutions.py` | ❌ W0 | ⬜ pending |
| DATA-02 draw / test / fold invariants, byte-identical rebuild, existing loaders, `predefined`, `site_preserved_kfold`, **(R+) `make_cv_split(SITE_CV_5X3)` all 3 repeats** | 06-10, 06-11 | 4–5 | — | unit | `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest -q tests/test_datasets_selection.py tests/test_datasets_label_csv_loaders.py` | ❌ W0 | ⬜ pending |
| DATA-02 `verify` exit 0 / tamper exit 3 / foreign CWD / shared exit-code table (R-41) / paths from env or flag, never CWD (R-42) | 06-13, 06-15 | 6–7 | tampered outputs (sha256 check) | CLI subprocess vs fake server | `cd "$REPO/experiments" && ../src/backend/.venv/bin/python -m pytest -q tests/test_tcga_nsclc_selection_cli.py` | ❌ W0 | ⬜ pending |
| DATA-03 TIFF header walk (classic / BigTIFF), real-layout description strings, ranges, per-request retry, bounded bytes, abort on 200 | 06-09, 06-14 | 3, 7 | raw description text never persisted (C6) | unit | `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest -q tests/test_datasets_tiff_header.py` | ❌ W0 | ⬜ pending |
| DATA-04 resume / 200 / 416 / offset / md5 / 429 / 404 / drift, disk guard, adopt/skip incl. `spike/1`, unsafe identity/path, prune | 06-02, 06-17 | 3, 7 | MD5 mismatch; disk exhaustion; unsafe path | unit + CLI | `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest -q tests/test_datasets_download.py` · `cd "$REPO/experiments" && ../src/backend/.venv/bin/python -m pytest -q tests/test_tcga_nsclc_download_cli.py` | ❌ W0 | ⬜ pending |
| DATA-04 registry never discovers `.part` / quarantined files or cohort sidecars (CSV / PNG / JSONL); real `SlideRegistry` + `SUPPORTED_EXTENSIONS`, backend suite for layering | 06-17 | 7 | partial or quarantined file served | backend unit | `cd "$REPO/src/backend" && .venv/bin/python -m pytest -q tests/test_cohort_file_discovery.py` | ❌ W0 | ⬜ pending |
| DATA-05 QC from real OpenSlide properties (synthetic Aperio), exception → code mapping, contact sheet blinded / order, confounders, replacement, E2E loop | 06-03, 06-12, 06-15, 06-19 | 4–8 | — | unit + CLI | `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest -q tests/test_datasets_qc.py tests/test_datasets_replacement.py` · `cd "$REPO/experiments" && ../src/backend/.venv/bin/python -m pytest -q tests/test_tcga_nsclc_qc_cli.py` | ❌ W0 | ⬜ pending |
| DATA-06 (API part) patterns, committed / registry profiles, shapes, redaction, **openapi-enumerated** GET scan (C3) | 06-01 | 1 | identifier leak via GET payloads (`display_name`) | unit + backend | `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest -q tests/test_privacy.py tests/test_slide_display_name.py` · `cd "$REPO/src/backend" && .venv/bin/python -m pytest -q tests/test_tcga_redaction.py` | ❌ W0 | ⬜ pending |
| DATA-06 (docs) README / runbook / YAML carry the exact `TCGA_ACKNOWLEDGEMENT` + `GDC_CITATION` constants | 06-20 | 9 | — | unit | `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest -q tests/test_datasets_docs.py` | ❌ W0 | ⬜ pending |
| R-43 / XR-09 committed-artifact policy: allowed shapes pass, identifiers rejected, registry profile, `artifact_ref`, plain scan unchanged, **(R+) all 8 existing `experiments/benchmarks/*.json` pass** | 06-05 | 2 | committed-artifact identifier leak | unit | `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest -q tests/test_privacy.py` | ❌ W0 | ⬜ pending |
| Torch-free datasets modules (`test_datasets_modules_import_no_heavy_deps`: importing `wsi_ai.privacy` and `wsi_ai.datasets.tcga_nsclc` leaves torch, httpx, openslide out of `sys.modules`) | 06-01 (re-run every task) | 1–11 | — | subprocess | `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest -q tests/test_datasets_torch_free.py` | ❌ W0 | ⬜ pending |
| Torch-free API invariant (no regression) | all | — | — | smoke | `cd "$REPO/src/backend" && .venv/bin/python -m pytest -q tests/test_analysis_api.py -k does_not_import_torch` | ✅ | ⬜ pending |

*Status: ⬜ pending · ✅ green · ❌ red · ⚠️ flaky*

**Research-recommended additional tests (R+) — the planner binds each to a task:** `test_header_dims_come_from_ifd` (C5); `test_no_raw_description_fields_in_outputs` (C6); `test_qc_maps_mpp_tolerance_and_patch_count_errors` (C7, both `limit_name`s); `test_dzi_xml_passes_with_url_fields`, `test_barcode_and_uuid_after_underscore_flagged`, `test_prose_data_slash_cases` (C4 / Pitfall 10); `test_openapi_enumeration_not_blind` (C3); `test_task_yaml_is_ascii_and_quotes_release` and a `load_task_config` round trip under a non-UTF-8 default encoding (`PYTHONUTF8=0 LC_ALL=C`); `test_manifest_tsv_sorted_and_trailing_newline_normalised`; `test_probe_retries_each_request_on_transport_error`; `test_site_representative_and_slug_truncation` (C9); `test_synthetic_aperio_fixture_properties` (Pattern 7); `test_mock_transport_streaming_helper` (Pattern 6); a parity or gap-record test against `spikelib.sanitize` (XR-09 / R-43).

---

## Wave 0 Requirements

- [ ] `src/ai/tests/gdc_fixtures.py` (06-04; extended by 06-08, 06-10) — synthetic metadata: multi-slide samples (incl. DX1 + DX10), swapped TSS codes, real-shaped annotation categories, a `Redaction` annotation, unsafe `file_name` / `file_id` rows, an OICR-style alias pair, a > 48-char institution name, a 20x and a MIRAX / J2K header record, and a deliberately unsorted manifest TSV
- [ ] `src/ai/tests/fake_gdc_server.py` (06-04; recommended location, `experiments/tests/` is the alternative, Open Question 2) — Range / 416 / 200 / 429 / 5xx / reset / HEAD-400 behaviours
- [ ] `src/ai/tests/fixtures/committed_artifact_shapes.py` (06-05; no `fixtures` module clash today: `importlib.util.find_spec("fixtures")` is `None`)
- [ ] `experiments/tests/conftest.py` (exists; 06-04) — modified to add `src/ai/tests` to `sys.path`
- [ ] `src/ai/tests/aperio_fixtures.py` (06-09) — shared helper building synthetic Aperio TIFFs (Pattern 7) for the header and QC tests
- [ ] wave 1 (06-01): `src/ai/tests/{test_privacy,test_slide_display_name,test_datasets_errors,test_datasets_torch_free}.py`, `src/backend/tests/test_tcga_redaction.py` (06-05 extends `test_privacy.py`)
- [ ] wave 2 (06-06): `src/ai/tests/{test_datasets_gdc,test_datasets_institutions}.py` (06-16 extends `test_datasets_institutions.py`)
- [ ] wave 3: `src/ai/tests/test_datasets_selection.py` (06-08; extended by 06-10, 06-11, 06-16), `src/ai/tests/test_datasets_tiff_header.py` (06-09; extended by 06-14), `src/ai/tests/test_datasets_download.py` (06-02; extended by 06-17)
- [ ] wave 4–5: `src/ai/tests/test_datasets_qc.py` (06-03; extended by 06-12, 06-19), `src/ai/tests/test_datasets_label_csv_loaders.py` (06-11)
- [ ] wave 6–7: `experiments/tests/test_tcga_nsclc_selection_cli.py` (06-13; extended by 06-15), `src/ai/tests/test_datasets_replacement.py` (06-15), `experiments/tests/test_tcga_nsclc_download_cli.py` and `src/backend/tests/test_cohort_file_discovery.py` (06-17)
- [ ] wave 8–9: `experiments/tests/test_tcga_nsclc_qc_cli.py` (06-19), `src/ai/tests/test_datasets_docs.py` (06-20)
- [x] No framework install needed — pytest 9.1.1 and all phase packages are already installed

---

## Manual-Only Verifications

| Behavior | Requirement | Why Manual | Test Instructions |
|----------|-------------|------------|-------------------|
| Real metadata freeze against GDC (release recorded; accept drift past DR46 with `--accept-release`) | DATA-01 (R) | live GDC network, user-approved (≈ 3 MB) | user approves or runs `build_selection.py freeze`; check `data/raw/tcga_nsclc/metadata/freeze_v1.json` records the release and every sha256 |
| Annotation and institution-alias reconciliation sign-off (incl. the 3 real annotation spellings, OICR/Ottawa merge, representative-name rule) | DATA-01 | human judgment (06-01 task 9 checkpoint) | review each newly classified category (exclude / keep, with rationale) and each merge before the real draw; record in `docs/dataset-tcga-nsclc.md` |
| Header probe over the real frame | DATA-03 (R) | live GDC network (≈ 794 files × ≤ 4 Range reads; ≈ 0.3–3.5 h) | user approves or runs `probe_headers.py run`; `qc/headers_v1.jsonl` covers 100% of `frame_v1.csv` |
| Q-A cohort size and Q-B magnification policy | DATA-02, DATA-03 | user decision (06-02 task 6 checkpoint) | read `qc/header_summary_v1.json` and both simulated outcomes; confirm `--cohort-size` and `--mag-policy`; `summary_v1.json.magnification_policy` records requested / applied / balance_feasible / fallback_reason / rule |
| Pilot download `download.py fetch --limit 2` (research: measure with `--concurrency 2`) | DATA-04 (R pilot) | live network (≈ 1.5 GB) | run or approve; record pilot MB/s in the runbook |
| Full download `download.py fetch --concurrency 3` | DATA-04 (R), DATA-05 (R) | ≈ 127 GB; research measured 0.5–1.4 MB/s single-stream, so roughly 1–3 days; resumable | user runs it; `download.py status` shows `verified == selected`, `failed == 0` |
| Blinded QC contact-sheet review | DATA-05 | visual inspection | inspect `qc/contact_sheet_p*.png`, fill `qc/manual_review.csv` (no blank decision); `qc/qc_final_v1.json` is `complete` |
| Post-replacement rebuild verify | DATA-02 (R) | needs the real downloaded and QC'd cohort | `build_selection.py verify` exits 0 after the final replacements and matches the committed `SHA256SUMS.v1` |

---

## Validation Sign-Off

- [ ] All tasks have `<automated>` verify or Wave 0 dependencies
- [ ] Sampling continuity: no 3 consecutive tasks without automated verify
- [ ] Wave 0 covers all MISSING references
- [ ] No watch-mode flags
- [ ] Feedback latency < 30s
- [ ] `nyquist_compliant: true` set in frontmatter

**Approval:** pending
