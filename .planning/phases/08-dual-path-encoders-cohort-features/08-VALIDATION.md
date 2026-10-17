---
phase: 08
slug: dual-path-encoders-cohort-features
# status lifecycle: draft (seeded by plan-phase) → validated (set by validate-phase §6)
# audit-milestone §5.5 distinguishes NOT-VALIDATED (draft) from PARTIAL (validated + nyquist_compliant: false) (#2117)
status: draft
nyquist_compliant: false
wave_0_complete: false
created: 2026-10-17
---

# Phase 08 — Validation Strategy

> Per-phase validation contract for feedback sampling during execution.

---

## Test Infrastructure

| Property | Value |
|----------|-------|
| **Framework** | pytest 9.1.1 (wsi_ai, backend, experiments); Vitest + Playwright (frontend) |
| **Config file** | `src/ai/pyproject.toml` `[tool.pytest.ini_options]`; `experiments/pytest.ini` + `experiments/conftest.py` (autouse `_isolate_wsi_env`); backend `pytest.ini` |
| **Quick run command** | `cd src/ai && ../backend/.venv/bin/python -m pytest tests/test_encoder_specs_dual.py tests/test_timm_encoders.py tests/test_multi_encoder_extraction.py -q -rs` |
| **Full suite command** | `cd src/ai && ../backend/.venv/bin/python -m pytest -q` ; `cd src/backend && .venv/bin/python -m pytest -q` ; `cd experiments && ../src/backend/.venv/bin/python -m pytest tests -q` ; `cd src/frontend && npx vitest run && npx tsc --noEmit && npx vite build && npx playwright test` |
| **Estimated runtime** | quick ~60 s; full ~15-20 min (wsi_ai dominates) |
| **Start baseline (AGENTS.md, F-07)** | wsi_ai 1427 passed + 1 skipped; backend 177; experiments 426; vitest 24; Playwright 1 |

---

## Sampling Rate

- **After every task commit:** the task's own `<automated>` command (each task names one), plus `pytest tests/test_cohort_batch.py tests/test_privacy.py -q` whenever `cohort_batch.py` or the shape fixture changes (F-03/F-04)
- **After every plan wave:** the full wsi_ai, backend and experiments suites; vitest + `tsc --noEmit` + `vite build` after 08-10
- **Before `/gsd-verify-work`:** all suites green incl. Playwright; real-run items of 08-01/08-02/08-16/08-03 satisfied; grep gates = 0
- **Max feedback latency:** 120 seconds for task-level commands (real GPU runs excluded)

---

## Per-Task Verification Map

| Task ID | Plan | Wave | Requirement | Threat Ref | Secure Behavior | Test Type | Automated Command | File Exists | Status |
|---------|------|------|-------------|------------|-----------------|-----------|-------------------|-------------|--------|
| 08-04-01 | 04 | 1 | ENC-01 | T-08-05 | identities unchanged; specs metadata-only | unit | `pytest tests/test_encoder_specs_dual.py tests/test_contract_regression_pins.py -q` | ❌ W0 | ⬜ pending |
| 08-04-02 | 04 | 1 | ENC-01, ENC-04 | T-08-01..03 | tamper refused; NC unavailable without sha-bound record; no path in reasons | unit | `pytest tests/test_encoder_specs_dual.py -q` | ❌ W0 | ⬜ pending |
| 08-04-03 | 04 | 1 | ENC-01 | T-08-02 | licence gate before network; exit codes 0-3 | unit | `pytest tests/test_encoder_specs_dual.py -k "cli or download or accept or status" -q` | ❌ W0 | ⬜ pending |
| 08-06-01 | 06 | 1 | ENC-02 | T-08-07 | finalize-all-then-publish | unit | `pytest tests/test_multi_encoder_extraction.py tests/test_feature_cache_and_extraction.py -q` | ❌ W0 | ⬜ pending |
| 08-06-02 | 06 | 1 | ENC-03 | T-08-06 | exact-token SQL, bound params | unit | `pytest tests/test_multi_encoder_extraction.py tests/test_worker.py -q` | ❌ W0 | ⬜ pending |
| 08-11-01..03 | 11 | 1 | ENC-05, ENC-02 | T-08-09..12 | registry profile; no vacuous N/N; test slides excluded | unit | `pytest tests/test_cohort_batch.py tests/test_runtime_memory.py -q -rs` | extend + ❌ W0 | ⬜ pending |
| 08-12-01..03 | 12 | 1 | ENC-05 | T-08-13..16 | committed JSON role labels only; synthetic refused in benchmarks dir | unit | `pytest tests/test_multi_encoder_benchmark.py tests/test_privacy.py -q` ; `cd experiments && pytest tests/test_benchmark_json_hygiene.py -q` | ❌ W0 | ⬜ pending |
| 08-05-01 | 05 | 2 | ENC-01 | T-08-SC | package-legitimacy human gate | checkpoint | n/a (blocking-human) | — | ⬜ pending |
| 08-05-02..03 | 05 | 2 | ENC-01, ENC-04 | T-08-17..20 | offline load, no Hub egress, 224 guard | unit (`requires_timm`) | `pytest tests/test_timm_encoders.py tests/test_encoder_and_dataset.py -q -rs` | ❌ W0 | ⬜ pending |
| 08-09-01..02 | 09 | 2 | ENC-03, ENC-04 | T-08-21..26 | input validation; NC 409; predict 422; no torch in API | integration | `cd src/backend && pytest tests/test_multi_encoder_api.py tests/test_analysis_api.py -q` | ❌ W0 | ⬜ pending |
| 08-01-01 | 01 | 3 | ENC-01 | T-08-38 | Q-C confirmation by the user | checkpoint | n/a (blocking-human) | — | ⬜ pending |
| 08-01-02..03 | 01 | 3 | ENC-01, ENC-04 | T-08-38..41 | real offline 768-d, golden, fp16 >= 0.999 | real | `weights status` assert + `pytest tests/test_timm_encoders.py -q -rs` (no skips) | ❌ W0 | ⬜ pending |
| 08-07-01..03 | 07 | 3 | ENC-02 | T-08-27..30 | single read; all-or-nothing; per-encoder OOM | unit (+CUDA, +real resnet) | `pytest tests/test_multi_encoder_extraction.py -q -rs` | extend | ⬜ pending |
| 08-10-01..02 | 10 | 3 | ENC-03 | T-08-35..37 | licence badge; gating over every required encoder | vitest | `cd src/frontend && npx vitest run && npx tsc --noEmit && npx vite build && npx playwright test` | extend | ⬜ pending |
| 08-08-01..03 | 08 | 4 | ENC-03, ENC-02, ENC-04 | T-08-31..34 | stale weights refused; no silent CPU; import guard | unit | `pytest tests/test_worker.py tests/test_features_import_guard.py -q -rs` | ❌ W0 | ⬜ pending |
| 08-13-01..03 | 13 | 4 | ENC-05, ENC-02 | T-08-42..46 | upstream integrity; exit 6 unless N/N; exit 3 for Phase 8 leaks | unit | `cd experiments && pytest tests/test_prepare_features_multi.py tests/test_prepare_features_batch.py -q` | ❌ W0 | ⬜ pending |
| 08-14-01..03 | 14 | 4 | ENC-05 | T-08-47..51 | XR-09 writer; gpu_busy 5; CWD-independent lock | unit | `cd experiments && pytest tests/test_benchmark_multi.py tests/test_gpu_lease_cli.py -q` | ❌ W0 | ⬜ pending |
| 08-02-01..03 | 02 | 5 | ENC-02, ENC-03 | T-08-56..58 | SC2 real test not skipped; report id-free | real | `pytest tests/test_worker.py -k real_worker_multi_encoder -q -rs` (1 passed) + report greps | — | ⬜ pending |
| 08-15-01..03 | 15 | 5 | ENC-05 | T-08-52..55 | test slides never benchmarked; no shell; XR-17 | unit | `cd experiments && pytest tests/test_benchmark_multi.py -q` | extend | ⬜ pending |
| 08-16-01..03 | 16 | 6 | ENC-05 | T-08-59..62 | committed JSON clean; gate checked; parity before commit | real | the Task 2/3 python asserts + `pytest tests/test_benchmark_json_hygiene.py -q` | — | ⬜ pending |
| 08-03-01..03 | 03 | 7 | ENC-05, ENC-02 | T-08-63..66 | N/N or BLOCKED; report id-free | real | registry/failures.json assert one-liner + report greps | — | ⬜ pending |
| 08-17-01..02 | 17 | 8 | ENC-01..05 | T-08-67..68 | honesty labels; no ids | docs | grep commands in 08-17 verify blocks | — | ⬜ pending |
| 08-18-01..03 | 18 | 9 | ENC-01..05 | T-08-69..70 | evidenced statuses | all suites | full suite command above + exit-check one-liners | — | ⬜ pending |

*Status: ⬜ pending · ✅ green · ❌ red · ⚠️ flaky*

---

## Wave 0 Requirements

- [ ] `src/ai/tests/test_encoder_specs_dual.py` — ENC-01 + weights CLI D-50 exit codes (08-04)
- [ ] `src/ai/tests/test_multi_encoder_extraction.py` — ENC-02 (08-06, extended in 08-07)
- [ ] `src/ai/tests/test_runtime_memory.py` — D-49 sampler (08-11)
- [ ] `src/ai/tests/test_multi_encoder_benchmark.py` — XR-09 writer, D-43 rule (08-12)
- [ ] `src/ai/tests/test_timm_encoders.py` + conftest markers/fixtures (`requires_timm`, `requires_dual_weights`, `gpu_lease_free`, `cmu1_manifest`, `make_tiny_encoder` keywords) (08-05)
- [ ] `src/backend/tests/test_multi_encoder_api.py` — ENC-03 (08-09)
- [ ] `src/ai/tests/test_features_import_guard.py` — ENC-04 (08-08)
- [ ] `experiments/tests/test_prepare_features_multi.py` — ENC-05, XR-12, XR-17 (08-13)
- [ ] `experiments/tests/test_benchmark_multi.py` — XR-09, XR-12, XR-17 benchmark halves (08-14, 08-15)
- [ ] `src/ai/tests/data/encoder_golden.json` — written once with `WSI_TEST_WRITE_GOLDEN=1` (08-01)
- [ ] `src/ai/tests/fixtures/committed_artifact_shapes.py` edit in the same commit as the writer (08-12)
- Framework install: none (timm/safetensors already in the venv; 08-05 records them in `[ml]` after the user's approval)

---

## Manual-Only Verifications

| Behavior | Requirement | Why Manual | Test Instructions |
|----------|-------------|------------|-------------------|
| Q-C non-commercial confirmation | ENC-01 | licence consent must be the user's own message | 08-01 Task 1 checkpoint; reply quoted verbatim |
| Package legitimacy of timm/safetensors | ENC-01 | [SUS] seam flags; blocking-human gate | 08-05 Task 1 checkpoint (pypi.org checks) |
| Approval of GPU benchmark session and overnight cohort run | ENC-05 | shared GPU, multi-hour runs, AC power/performance mode | 08-16 Task 1 and 08-03 Task 1 checkpoints |
| Thermal behaviour over 30 min | ENC-05 | needs the real machine idle on AC power | 08-16 Task 3 (automated assertions on the committed JSON afterwards) |

---

## Validation Sign-Off

- [ ] All tasks have `<automated>` verify or Wave 0 dependencies
- [ ] Sampling continuity: no 3 consecutive tasks without automated verify
- [ ] Wave 0 covers all MISSING references
- [ ] No watch-mode flags
- [ ] Feedback latency < {N}s
- [ ] `nyquist_compliant: true` set in frontmatter

**Approval:** {pending / approved YYYY-MM-DD}
