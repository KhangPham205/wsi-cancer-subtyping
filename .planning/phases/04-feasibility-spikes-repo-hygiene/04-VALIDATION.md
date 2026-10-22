---
phase: 4
slug: feasibility-spikes-repo-hygiene
# status lifecycle: draft (seeded by plan-phase) → validated (set by validate-phase §6)
# audit-milestone §5.5 distinguishes NOT-VALIDATED (draft) from PARTIAL (validated + nyquist_compliant: false) (#2117)
status: draft
nyquist_compliant: false
wave_0_complete: false
created: 2026-09-29
---

# Phase 4 — Validation Strategy

> Per-phase validation contract for feedback sampling during execution.
> Source: `04-RESEARCH.md` §Validation Architecture (2026-09-29) and `04-CONTEXT.md` <plan_breakdown>.
> All Python commands use `src/backend/.venv/bin/python` (written `$PY`); `$REPO` is the quoted repo root.

---

## Test Infrastructure

| Property | Value |
|----------|-------|
| **Framework** | pytest 9.1.1 (wsi_ai `src/ai`, backend `src/backend`, experiments `experiments/`); vitest; Playwright; `tsc --noEmit`; `vite build` |
| **Config file** | `src/ai/pyproject.toml`, `src/backend/pyproject.toml:41-47` (`addopts = "-ra -q"`, no marker filter); `experiments/` has none today — 04-01 creates `experiments/tests/conftest.py`; `src/frontend/{vite.config.ts,tsconfig.json,playwright.config.ts}` |
| **Quick run command** | The single most relevant targeted file for the code just touched (see Per-Task map), e.g. `cd "$REPO/src/ai" && $PY -m pytest -q tests/test_patch_extraction.py tests/test_patch_manifest.py`; backend during 04-02 Tasks 2–7: `cd "$REPO/src/backend" && $PY -m pytest -q --ignore=tests/test_phase2_real_svs.py` |
| **Full suite command** | `cd "$REPO/src/ai" && $PY -m pytest -q` · `cd "$REPO/src/backend" && $PY -m pytest -q` then `$PY -m pytest -q tests/test_phase2_real_svs.py -rs` · `cd "$REPO/experiments" && $PY -m pytest tests -q` · `cd "$REPO/src/frontend" && npx vitest run && npx tsc --noEmit && npx vite build && npx playwright test` |
| **Estimated runtime** | Not measured (no suite was run during research; only `--collect-only`). Baselines: wsi_ai 207, backend 88, experiments 4, vitest 16, Playwright 1 |

---

## Sampling Rate

- **After every task commit:** run that task's targeted quick command (never an unfiltered backend `pytest -q` during 04-02 Tasks 2–7 — it re-publishes the real CMU-1 manifest via `test_phase2_real_svs.py::test_persistent_extraction`; RESEARCH Pitfall 1).
- **After every plan wave:** run the plan's own Verify block in the order the plan gives (full suites; the backend real-SVS module only after the 04-02 fingerprint gate has passed once).
- **Before `/gsd-verify-work`:** all five suites green and every `experiments/benchmarks/*.json` passes `test_benchmark_json_hygiene.py`.
- **Never during a D-20 measurement window** (SPK-01, SPK-02 embedder, SPK-03 GPU runs): no suite, build, `pip` run or download. The wsi_ai CUDA tests (`test_cuda_fp16_matches_fp32`, `test_cuda_extraction`) contend for the 4 GB GPU.
- **Max feedback latency:** not measured; targeted single-file runs are the per-task signal.

---

## Per-Task Verification Map

Task IDs are finalized in the PLAN.md files; rows below are keyed by plan and requirement.

| Task ID | Plan | Wave | Requirement | Threat Ref | Secure Behavior | Test Type | Automated Command | File Exists | Status |
|---------|------|------|-------------|------------|-----------------|-----------|-------------------|-------------|--------|
| 04-01 (gitignore + hygiene test) | 01 | 1 | HYG-01 | T-04 data exposure | `data/*` never tracked; source `lib/` dirs not ignored | integration (`git check-ignore --no-index`) | `cd "$REPO/src/backend" && $PY -m pytest -q tests/test_repo_hygiene.py` | ❌ W0 | ⬜ pending |
| 04-01 (path leaks) | 01 | 1 | HYG-03 | T-04 info disclosure | no filesystem path in any JSON response | unit + integration | `cd "$REPO/src/backend" && $PY -m pytest -q tests/test_patch_api.py tests/test_api_slides.py` | ❌ W0 (new tests) | ⬜ pending |
| 04-01 (import guard) | 01 | 1 | HYG-03 / D-41 | T-04 API isolation | API process imports no torch/timm/qdrant_client/weasyprint | integration | `cd "$REPO/src/backend" && $PY -m pytest -q tests/test_analysis_api.py -k does_not_import_torch` | ✅ (extended) | ⬜ pending |
| 04-01 (spikelib + JSON hygiene) | 01 | 1 | HYG-01 / D-04 / D-17 / D-18 | T-04 leak, path traversal | `sanitize()` rejects paths/barcodes/UUIDs/URLs; `--out` confined | unit | `cd "$REPO/experiments" && $PY -m pytest tests -q -k "spikelib or benchmark_json"` | ❌ W0 | ⬜ pending |
| 04-02 (goldens, test-first) | 02 | 2 | HYG-02 | T-04 integrity | existing `ext_`/fingerprint unchanged | unit (pass on UNCHANGED code first) | `cd "$REPO/src/ai" && $PY -m pytest -q tests/test_patch_extraction.py -k ExtractionIdentityRegression` | ❌ W0 | ⬜ pending |
| 04-02 (tolerance + limits) | 02 | 2 | HYG-02 | T-04 input validation | tolerance bounded [0, 0.10]; caps raise, never truncate | unit | `cd "$REPO/src/ai" && $PY -m pytest -q tests/test_patch_extraction.py tests/test_patch_manifest.py` | ❌ W0 | ⬜ pending |
| 04-02 (backend + batch) | 02 | 2 | HYG-02 | T-04 input validation | 422 codes; same `ext_` backend vs batch | unit + integration | `cd "$REPO/src/backend" && $PY -m pytest -q --ignore=tests/test_phase2_real_svs.py` · `cd "$REPO/experiments" && $PY -m pytest tests -q -k prepare_manifest` | ❌ W0 | ⬜ pending |
| 04-02 (real CMU-1 gate) | 02 | 2 | HYG-02 (R) | T-04 integrity | real artifact never overwritten (tmp `processed_dir`) | real-data integration, must PASS not SKIP | `cd "$REPO/src/backend" && $PY -m pytest -q tests/test_phase2_real_svs.py::test_cmu1_extraction_id_and_fingerprint_unchanged -rs` | ❌ W0 | ⬜ pending |
| 04-03 (LLM logic) | 03 | 3 | SPK-01 | — | never calls `/api/pull`; decision rules | unit (offline) | `cd "$REPO/experiments" && $PY -m pytest -q tests/test_spike_llm_logic.py` | ❌ W0 | ⬜ pending |
| 04-03 (retrieval logic) | 03 | 3 | SPK-02 | — | embed body `truncate:false`, `num_gpu:0` | unit (offline; qdrant case `importorskip`) | `cd "$REPO/experiments" && $PY -m pytest -q tests/test_spike_retrieval_logic.py` | ❌ W0 | ⬜ pending |
| 04-03 (JSON outputs) | 03 | 3 | SPK-01, SPK-02 | T-04 leak | committed JSON clean | unit + `jq` | `cd "$REPO/experiments" && $PY -m pytest -q tests/test_benchmark_json_hygiene.py && jq -e '.decision.verdict' "$REPO/experiments/benchmarks/llm_runtime.json"` | ❌ (produced by run) | ⬜ pending |
| 04-04 (encoder logic) | 04 | 4 | SPK-03 | T-04 licence gate | NC weights refused before network without `--accept-license` | unit (offline) | `cd "$REPO/experiments" && $PY -m pytest -q tests/test_spike_encoder_logic.py` | ❌ W0 | ⬜ pending |
| 04-04 (GDC logic) | 04 | 4 | SPK-04 | T-04 leak, tampering | report has roles, not UUIDs; MD5 verify | unit (offline) | `cd "$REPO/experiments" && $PY -m pytest -q tests/test_spike_gdc_logic.py` | ❌ W0 | ⬜ pending |
| 04-04 (PDF logic) | 04 | 4 | SPK-05 | T-04 SSRF-like fetch | fetcher allows `data:` only | unit (`importorskip("weasyprint")` for render smoke) | `cd "$REPO/experiments" && $PY -m pytest -q tests/test_spike_pdf_logic.py` | ❌ W0 | ⬜ pending |
| 04-04 (ledger) | 04 | 4 | SC-3 (estimates) | — | every E row measured or deferred | unit + integration | `cd "$REPO/experiments" && $PY -m pytest -q tests/test_estimates_ledger.py` | ❌ W0 | ⬜ pending |

*Status: ⬜ pending · ✅ green · ❌ red · ⚠️ flaky*

---

## Wave 0 Requirements

- [ ] `src/backend/tests/test_repo_hygiene.py` — HYG-01 (04-01)
- [ ] `experiments/tests/conftest.py`, `experiments/tests/test_spikelib.py`, `experiments/tests/test_benchmark_json_hygiene.py` — shared spike fixtures and the JSON guard (04-01)
- [ ] New HYG-03 tests in `src/backend/tests/test_patch_api.py` and `test_api_slides.py::test_health` (04-01)
- [ ] wsi_ai `TestExtractionIdentityRegression` goldens — written and green on the **unchanged** code before any HYG-02 change (04-02 Task 1)
- [ ] `experiments/tests/test_prepare_manifest_tolerance.py` (04-02)
- [ ] `experiments/tests/test_spike_llm_logic.py`, `test_spike_retrieval_logic.py` (04-03)
- [ ] `experiments/tests/test_spike_encoder_logic.py`, `test_spike_gdc_logic.py`, `test_spike_pdf_logic.py`, `test_estimates_ledger.py` (04-04)

No framework install is needed; every suite already exists.

---

## Manual-Only Verifications

| Behavior | Requirement | Why Manual | Test Instructions |
|----------|-------------|------------|-------------------|
| Live Qwen2.5-7B measurement + R-15 verdict | SPK-01 | Needs a user-pulled model, a clean D-20 window and a live Ollama server; R-33 forbids live-LLM pytest in Phase 4 | After user pulls: `$PY experiments/spikes/spike_llm_runtime.py --model qwen2.5:7b-instruct-q4_K_M --expect-digest 845dbda0… --out experiments/benchmarks/llm_runtime.json`; then `jq .decision` + hygiene test |
| Live bge-m3 embed + qdrant `:memory:` | SPK-02 | Needs pulled model and the approved install | `spike_embedder_runtime.py …` then `spike_qdrant_memory.py …`; `jq` + hygiene test |
| Constrained install of timm/qdrant-client/weasyprint | SPK-02/03/05 | User approval (D-19); packages flagged SUS by the legitimacy heuristic (RESEARCH §Package Legitimacy Audit) | `pip install --dry-run -r … -c constraints-spikes.txt`, review that torch/torchvision/numpy/pydantic do not change, then install |
| NC weights fetch + offline load/throughput/precision | SPK-03 | User must type `--accept-license cc-by-nc-4.0` (Q-C); GPU window | `spike_timm_encoders.py fetch --accept-license cc-by-nc-4.0` then `run …` |
| TCGA download, resume, MD5, OpenSlide decode | SPK-04 | User-approved ≈1–2 GB download | `spike_gdc_download.py select` → `download` → `report` |
| WeasyPrint VI render | SPK-05 | Needs the approved install | `spike_weasyprint_vi.py --out experiments/benchmarks/weasyprint_vi.json` |
| ADR-28..31 draft acceptance | SPK-01..05 | User decision at phase verification (D-39) | Review drafts; record outcome in `docs/phase4-report.md` |

---

## Validation Sign-Off

- [ ] All tasks have `<automated>` verify or Wave 0 dependencies
- [ ] Sampling continuity: no 3 consecutive tasks without automated verify
- [ ] Wave 0 covers all MISSING references
- [ ] No watch-mode flags
- [ ] Feedback latency measured and recorded
- [ ] `nyquist_compliant: true` set in frontmatter

**Approval:** pending
