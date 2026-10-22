---
phase: "14"
slug: "assistant-service-integration"
# status lifecycle: draft (seeded by plan-phase) → validated (set by validate-phase §6)
# audit-milestone §5.5 distinguishes NOT-VALIDATED (draft) from PARTIAL (validated + nyquist_compliant: false) (#2117)
status: draft
nyquist_compliant: false
wave_0_complete: false
created: "2026-10-22"
---

# Phase 14 — Validation Strategy

> Per-phase validation contract for feedback sampling during execution.
> Source: `14-RESEARCH.md` §Validation Architecture. Greenfield phase: every
> `test_assistant_*` / `test_job_kinds*` / `test_gpu_arbitration*` /
> `test_pipeline_gate` / `test_answer_cache` / `test_import_guard` file is Wave 0
> except the existing `test_worker.py`, `test_job_service.py`, `test_analysis_api.py`
> (extended in place) and the backend `ollama` marker.

---

## Test Infrastructure

| Property | Value |
|----------|-------|
| **Framework** | pytest 9.1.1 (ai/backend/experiments) + vitest + tsc + vite build (frontend) |
| **Config file** | `src/ai/pyproject.toml` (`-m 'not ollama'` + marker — present); `src/backend/pyproject.toml` (`addopts "-ra -q"`, `ollama` marker MISSING — 14-01/14-02 adds) |
| **Quick run command** | `cd src/backend && .venv/bin/python -m pytest tests/test_assistant_api.py -q` |
| **Full suite command** | `cd src/backend && .venv/bin/python -m pytest` + `cd src/ai && ../backend/.venv/bin/python -m pytest` (alone; load-sensitive) + `cd experiments && ../src/backend/.venv/bin/python -m pytest tests` + `cd src/frontend && npx vitest run && npx tsc --noEmit && npx vite build` |
| **Estimated runtime** | ~60–180 s synthetic per suite; live `-m ollama` ≈10–20 min (human-gated) |

---

## Sampling Rate

- **After every task commit:** Run affected test file(s) + import-guard file (`tests/test_import_guard.py`)
- **After every plan wave:** Run full backend + ai suites (ai alone), experiments suite, vitest + tsc
- **Before `/gsd:verify-work`:** Full suite must be green (wsi_ai, backend, experiments; vitest/Playwright unchanged-but-green); plain `pytest` deselects `ollama`
- **Max feedback latency:** 300 seconds (1200 s for live-gated runs)

---

## Per-Task Verification Map

| Task ID | Plan | Wave | Requirement | Threat Ref | Secure Behavior | Test Type | Automated Command | File Exists | Status |
|---------|------|------|-------------|------------|-----------------|-----------|-------------------|-------------|--------|
| 14-01-00 | 01 | 1 | SVC-01/02 | — | Task 0 interface audit; symbol table in SUMMARY | other | doc review `14-01-SUMMARY.md` | ❌ W0 | ⬜ pending |
| 14-01-01 | 01 | 1 | SVC-01 | — | 5-kind registry; lanes gpu×4/cpu×1; priorities 0/0/10/20/10; torch-free import | unit (subprocess) | `cd src/ai && ../backend/.venv/bin/python -m pytest tests/test_job_kinds_and_lanes.py -q` | ❌ W0 | ⬜ pending |
| 14-01-02 | 01 | 1 | SVC-01 | — | registry dispatch; `_job_id` injected; torch guard; legacy codes unchanged | unit | `cd src/ai && ../backend/.venv/bin/python -m pytest tests/test_worker.py -q` | ✅ (extends) | ⬜ pending |
| 14-01-03 | 01 | 1 | SVC-02 | T-14-01 | lease race single winner; stale takeover; sidecar cleared before flock release | unit | `cd src/ai && ../backend/.venv/bin/python -m pytest tests/test_gpu_arbitration.py -q` | ❌ W0 | ⬜ pending |
| 14-01-04 | 01 | 1 | SVC-02 | T-14-01 | R-26 order lease→unload→headroom→runner; `torch.cuda.is_initialized()` still False on headroom fail | unit | `cd src/ai && ../backend/.venv/bin/python -m pytest tests/test_gpu_arbitration.py -q -k "cuda_kind_order or unload or headroom"` | ❌ W0 | ⬜ pending |
| 14-01-05 | 01 | 1 | SVC-02 | — | lanes run concurrently; CLI-aware gpu claim; heartbeat; `JobInfo.priority/lane`; paths agree | integration | `cd src/backend && .venv/bin/python -m pytest tests/test_job_service.py tests/test_analysis_api.py tests/test_paths_agreement.py -q` | ✅ (extends) + ❌ W0 (`test_paths_agreement.py`) | ⬜ pending |
| 14-01-06 | 01 | 1 | SVC-02 | — | CLI yields at slide boundary; EncoderSlot drop/reload; R-25 CWD-independent defaults | integration | `cd experiments && ../src/backend/.venv/bin/python -m pytest tests/test_prepare_features_yield.py -q` | ❌ W0 | ⬜ pending |
| 14-01-07 | 01 | 1 | SVC-05 | T-14-02 | every Settings dir in tmp; R-40 autouse guard; dead-port Ollama default | unit | `cd src/backend && .venv/bin/python -m pytest tests/test_assistant_settings.py -q -k "isolate"` + both conftest guards | ❌ W0 | ⬜ pending |
| 14-02-01 | 02 | 2 | SVC-05 | — | fresh DB migrates to v1; reopen idempotent; newer version refused | unit | `cd src/ai && ../backend/.venv/bin/python -m pytest tests/test_assistant_store.py -q` | ❌ W0 | ⬜ pending |
| 14-02-02 | 02 | 2 | SVC-05 | — | evidence.json only via `evidence_io`; sha parity; no second serialiser | unit | `cd src/ai && ../backend/.venv/bin/python -m pytest tests/test_answer_cache.py -q` | ❌ W0 | ⬜ pending |
| 14-02-03 | 02 | 2 | SVC-04 | T-14-03 | pipeline gate before cache lookup; 1.0.0 real → 409; 1.1.0 persists; synthetic exempt | unit | `cd src/ai && ../backend/.venv/bin/python -m pytest tests/test_pipeline_gate.py -q` | ❌ W0 | ⬜ pending |
| 14-02-04 | 02 | 2 | SVC-04 | T-14-04 | insight 202→poll→200 cached; terminal-no-job; cached served while LLM down; no raw output | integration (real worker) | `cd src/backend && .venv/bin/python -m pytest tests/test_assistant_api.py tests/test_assistant_schemas.py -q` | ❌ W0 | ⬜ pending |
| 14-02-05 | 02 | 2 | SVC-04 | T-14-05 | sanitised rebuilt never re-sanitised; evidence route licence-aware; privacy scan green | integration | `cd src/backend && .venv/bin/python -m pytest tests/test_assistant_api.py -q -k "sanitiz or evidence or privacy or invalid_id"` | ❌ W0 | ⬜ pending |
| 14-02-06 | 02 | 2 | SVC-05 | — | settings validators (R-32/R-42/R-45); `generation_env` round-trip identity parity; DEV_GUIDE table | unit | `cd src/backend && .venv/bin/python -m pytest tests/test_assistant_settings.py -q` | ❌ W0 | ⬜ pending |
| 14-02-07 | 02 | 2 | SVC-04 | — | R-47 gate over Phase 9 `inference_pipeline_versions.json` (post-09-02; BLOCKED before) | unit | `cd src/ai && ../backend/.venv/bin/python -m pytest tests/test_pipeline_gate.py -q -k "shared_fixture or stale or exempt or persists"` | ❌ W0 | ⬜ pending |
| 14-03-01 | 03 | 3 | SVC-03 | — | 10 status states; GET-only probe; single-flight cache; preflight→HTTP map | integration + vitest | `cd src/backend && .venv/bin/python -m pytest tests/test_assistant_status.py -q` + `cd src/frontend && npx vitest run src/features/assistant` | ❌ W0 | ⬜ pending |
| 14-03-02 | 03 | 3 | SVC-06 | T-14-06 | FORBIDDEN_MODULES + absent modules (`analysis_worker`, `assistant_jobs`, `wsi_ai.retrieval`, `wsi_ai.testing`) absent in API | unit (subprocess) | `cd src/backend && .venv/bin/python -m pytest tests/test_import_guard.py tests/test_analysis_api.py -q` | ❌ W0 (`test_import_guard.py`) | ⬜ pending |
| 14-03-03 | 03 | 3 | SVC-02/06 R | — | live unload + live yield within D-42 VRAM/swap bounds; per-test JSON | live (`ollama`) | `cd src/ai && ../backend/.venv/bin/python -m pytest -m ollama tests/test_gpu_arbitration_live.py -q` | ❌ W0 + BLOCKED (env) | ⬜ pending |
| 14-03-04 | 03 | 3 | SVC-06 R | — | live CMU-1 E2E insight + follow-up; SYNTHETIC-TESTED content / REAL-VERIFIED runtime | live (`ollama`) | `cd src/backend && .venv/bin/python -m pytest -m ollama tests/test_assistant_live_ollama.py -q` | ❌ W0 + BLOCKED (env) | ⬜ pending |
| 14-03-05 | 03 | 3 | DOC | — | ADR-25; DEV_GUIDE settings + troubleshooting; counts in AGENTS.md | other | full suites + doc-grep checks | ✅ (suites) | ⬜ pending |

*Status: ⬜ pending · ✅ green · ❌ red · ⚠️ flaky*

Threat refs (Phase 14 register, planner expands into `<threat_model>` blocks): T-14-01 GPU-starvation/OOM via concurrent jobs or lost mutual exclusion · T-14-02 test contamination of real DBs · T-14-03 stale-pipeline output persisted as current (R-47) · T-14-04 prompt injection via follow-up question · T-14-05 raw LLM / path / PID exfiltration via API · T-14-06 heavy imports in API process (R-01).

---

## Wave 0 Requirements

- [ ] `src/ai/tests/test_job_kinds_and_lanes.py`, `test_gpu_arbitration.py`, `test_gpu_arbitration_live.py`, `test_assistant_store.py`, `test_answer_cache.py`, `test_assistant_jobs.py`, `test_pipeline_gate.py` — SVC-01/02/04/05
- [ ] `src/backend/tests/settings_factory.py` (non-`test_*` builder), `assistant_fixtures.py`, `test_paths_agreement.py`, `test_assistant_api.py`, `test_assistant_schemas.py`, `test_assistant_settings.py`, `test_assistant_status.py`, `test_import_guard.py`, `test_assistant_live_ollama.py` — SVC-02..06
- [ ] `experiments/tests/test_prepare_features_yield.py` — CLI yield (SVC-02)
- [ ] `src/frontend/src/features/assistant/{types,statusModel,AssistantStatusPanel}.tsx` + `services/assistantApi.ts` (+ tests) — SVC-03 UI
- [ ] `src/ai/wsi_ai/testing/fake_ollama.py` + `lease_scripts` CLI — shared test support (D-17)
- [ ] Backend `ollama` marker + `addopts "-m 'not ollama'"` in `src/backend/pyproject.toml` (R-33) — framework gap (Phase 13 owns `src/ai`)
- [ ] Source modules themselves (`job_kinds`, `errors`, `lease_yield`, `assistant_store`, `answer_cache`, `pipeline_gate`, `assistant_jobs`, `assistant_service`, `assistant_status`) — the implementation Wave 0

*(No existing test infrastructure covers phase requirements; listed test files are created by the plans; `test_worker.py` / `test_job_service.py` / `test_analysis_api.py` are extended in place.)*

---

## Manual-Only Verifications

| Behavior | Requirement | Why Manual | Test Instructions |
|----------|-------------|------------|-------------------|
| Qwen pull (~4.7 GB) + CMU-1/slides + weights + idle GPU/Ollama approval | SVC-02/06 R | Human-owned environment + credentials + GPU-arbitration window | Confirm no GPU job / large Ollama model active; pull pinned Qwen; provide CMU-1 + resnet weights; allow `-m ollama` runs |
| Live unload/yield bounds recorded (VRAM ≤600 MiB, reserved ≤64 MiB, SwapFree drop ≤256 MiB) or FAIL/BLOCKED | SVC-02 R | Physical VRAM/swap only measurable live | Run `test_gpu_arbitration_live.py`; record `assistant_arbitration_live_{unload,yield}.json`; never silently pass |
| Live E2E honesty label "SYNTHETIC-TESTED content; REAL-VERIFIED runtime" | SVC-06 R | Human accountability for honesty wording | Run `test_live_e2e_cmu1_report_and_followup`; check `$WSI_E2E_REPORT` honesty field + watermark first |
| `.env.example` edit | SVC-05 | Agent deny rule blocks the file | User adds every D-18 key per DEV_GUIDE §Configuration |
| ADR-25 number (or next free if taken) | DOC | Cross-branch numbering decision | Check `docs/DECISIONS.md` tail at execution time; update ROADMAP 14-03 line if not 25 |

*All other phase behaviors have automated verification.*

---

## Validation Sign-Off

- [ ] All tasks have `<automated>` verify or Wave 0 dependencies
- [ ] Sampling continuity: no 3 consecutive tasks without automated verify
- [ ] Wave 0 covers all MISSING references
- [ ] No watch-mode flags
- [ ] Feedback latency < 300s (1200 s live-gated)
- [ ] `nyquist_compliant: true` set in frontmatter

**Approval:** pending
