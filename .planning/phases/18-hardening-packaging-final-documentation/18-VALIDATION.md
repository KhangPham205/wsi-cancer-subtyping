---
phase: 18
slug: hardening-packaging-final-documentation
# status lifecycle: draft (seeded by plan-phase) → validated (set by validate-phase §6)
# audit-milestone §5.5 distinguishes NOT-VALIDATED (draft) from PARTIAL (validated + nyquist_compliant: false) (#2117)
status: draft
nyquist_compliant: false
wave_0_complete: false
created: 2026-10-21
---

# Phase 18 — Validation Strategy

> Per-phase validation contract for feedback sampling during execution.
> Source: `18-RESEARCH.md` § Validation Architecture. `REPO` is the repository root; the path
> contains spaces, so always quote it. `PY` = `"$REPO/src/backend/.venv/bin/python"` (the interpreter
> AGENTS.md uses for `src/ai` and `experiments`).

---

## Test Infrastructure

| Property | Value |
|----------|-------|
| **Framework** | pytest 9.1.1 (three Python suites: `src/backend`, `src/ai`, `experiments`); vitest 2.1.9, Playwright 1.63.0, `tsc --noEmit`, `vite build`; ruff 0.16.8 for the D-17 lint gate |
| **Config file** | `src/ai/pyproject.toml` (`addopts = "-ra -q -m 'not ollama'"`); `src/backend/pyproject.toml` (`testpaths = ["tests"]`, `asyncio_mode = "auto"`); `experiments/pytest.ini` (marker-only, loads `experiments/conftest.py`); `src/frontend/vite.config.ts`; `src/frontend/playwright.config.ts` |
| **Quick run command** | per task: the touched test files only, e.g. `cd "$REPO/src/ai" && "$PY" -m pytest -q tests/test_release.py` (never the `src/ai` or experiments full suites while another phase runs) |
| **Full suite command** | the five `AGENTS.md` commands, sequentially, `src/ai` alone: `cd "$REPO/src/backend" && .venv/bin/python -m pytest` ; `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest` ; `cd "$REPO/experiments" && ../src/backend/.venv/bin/python -m pytest tests` (≈ 14 min) ; `cd "$REPO/src/frontend" && npx vitest run && npx tsc --noEmit && npx vite build` ; `cd "$REPO/src/frontend" && npx playwright test` (build first; ports 8000, 8001, 4173, 4174 free) — plus the D-17 ruff gate (with the research F-2 exemption decision) and `"$PY" -m wsi_ai.release check --release experiments/configs/release_v1.yaml` |
| **Estimated runtime** | per-task quick loop ≤ 30 s; experiments full suite ≈ 14 min; `src/ai` full suite several minutes and must run on its own (load-sensitive tests) |

**Baseline caveat (research F-7):** the `src/ai` suite is not green in the working venv — 218 tests fail
or error for the missing `[rag-build]` extra (bs4, lxml, pypdf). Until the user-approved install,
"green" means no new failing id against the failing-id set recorded at plan start.

**Port contention (research):** Playwright, `scripts/run_demo.sh` and reproduction step R12 share ports
8000/4173; never run two of them at once.

---

## Sampling Rate

- **After every task commit:** run the task's own test file(s) (each under 30 s).
- **After every plan wave:** the backend suite, the new `src/ai`/`experiments` test files, `experiments/tests/test_benchmark_json_hygiene.py`, and the ruff gate.
- **Before `/gsd-verify-work`:** the five suites sequentially plus `tsc`, `vite build`, ruff and the release check against the recorded baseline; then the real gates whose prerequisites have landed.
- **Max feedback latency:** 30 seconds.

---

## Per-Task Verification Map

Seeded at requirement level from the research. The planner replaces `TBD` with final `<plan>-T<n>` task
IDs and waves once plans exist.

| Task ID | Plan | Wave | Requirement | Threat Ref | Secure Behavior | Test Type | Automated Command | File Exists | Status |
|---------|------|------|-------------|------------|-----------------|-----------|-------------------|-------------|--------|
| TBD | TBD | TBD | DOC-01 | T: absolute path or barcode in a committed manifest | Frozen tree order-independent and path-sensitive; `release check` names the changed file; no absolute paths or TCGA barcodes in `release_v1.yaml`; no torch import | unit | `src/ai`: `pytest -q tests/test_release.py` | ❌ W0 | ⬜ pending |
| TBD | TBD | TBD | DOC-01 | T: maintenance deletes live data | `prune-tmp` patterns only; young or locked entries skipped; symlinks never followed; `du` classes; no torch | unit | `src/ai`: `pytest -q tests/test_maintenance.py` | ❌ W0 | ⬜ pending |
| TBD | TBD | TBD | DOC-01 | T: path disclosure via health | `/api/health` has `app_version` and `data_dir_ok`, never `data_dir` | integration | `src/backend`: `pytest -q tests/test_api_slides.py -k health` | ✅ update | ⬜ pending |
| TBD | TBD | TBD | DOC-01 | — | Nested slide discovery without restart; cache reuse; bounded signature cost | unit | `src/backend`: `pytest -q tests/test_registry.py` | ✅ extend | ⬜ pending |
| TBD | TBD | TBD | DOC-01 | T: filesystem path leak; malformed-ID traversal | No filesystem path in any GET or error body; every path parameter rejects malformed IDs; route inventory complete | integration | `src/backend`: `pytest -q tests/test_no_path_leaks.py tests/test_route_id_validation.py` | ❌ W0 | ⬜ pending |
| TBD | TBD | TBD | DOC-01 | T: doctor mutates Ollama state | `doctor.py` schema and exit codes; no absolute paths; unknown `WSI_*` keys reported; no mutating Ollama calls; test doubles fail; no torch | unit | `src/backend`: `pytest -q tests/test_doctor.py` | ❌ W0 | ⬜ pending |
| TBD | TBD | TBD | DOC-01 (XR-13 / R-51, XR-06 / R-46) | T: reproduction writes into the real store; staged index reported as verified | bootstrap dry-run quoting and 3.12 refusal; `run_demo.sh` binds loopback; constraints filter; `reproduce_v1.py` dry-run, dirty-tree refusal, GPU-busy refusal; `::test_reproduce_knowledge_steps_offline_readonly_temp_outputs` (XR-13); `::test_reproduce_verifies_index_only_via_public_opener` (XR-06); triage budgets and `not_measured`; CWD independence | unit | `src/backend`: `pytest -q tests/test_setup_scripts.py` | ❌ W0 | ⬜ pending |
| TBD | TBD | TBD | DOC-01 (F-1) | T: internal IDs or paths in committed benchmark JSON | Every committed `experiments/benchmarks/*.json` passes the guard; the new schema names are registered in `MEASUREMENT_SCHEMAS` first | guard | `experiments`: `pytest -q tests/test_benchmark_json_hygiene.py` | ✅ register schemas | ⬜ pending |
| TBD | TBD | TBD | DOC-01 (D-17, F-2) | — | Lint gate passes with the recorded exemption decision for the version-pinned `generation/safety/engine.py` | static | `"$PY" -m ruff check --isolated --select F,B --ignore B008 [--per-file-ignores …] src/ai/wsi_ai src/backend/app src/backend/scripts experiments` | n/a | ⬜ pending |
| TBD | TBD | TBD | DOC-01 | — | Release check on the real tree | real gate | `"$PY" -m wsi_ai.release check --release experiments/configs/release_v1.yaml` | after 17-04, 11-31 | ⬜ pending |
| TBD | TBD | TBD | DOC-01 (R) | T: reproduction mutates the real data root | Clean-checkout reproduction; generated files and `active.json` only under temp dirs | real gate | `"$PY" src/backend/scripts/reproduce_v1.py --clone-to "$HOME/wsi-repro-v1" --data-root "$REPO/data" --out experiments/benchmarks/repro_v1.json` | after F-3, U-1 | ⬜ pending |
| TBD | TBD | TBD | DOC-02 | — | 14 docs-consistency tests (docs match code: routes, env vars, CLIs, test counts, ADR coverage) | unit | `src/backend`: `pytest -q tests/test_docs_consistency.py` | ❌ W0 | ⬜ pending |
| TBD | TBD | TBD | DOC-03 | T: unsourced or fabricated number in the report | Report source parsing; pointer/value/percent checks; unused/undefined keys; requirement coverage; forbidden content; acknowledgement; untracked artefact; no torch | unit | `src/ai`: `pytest -q tests/test_report_sources.py` | ❌ W0 | ⬜ pending |
| TBD | TBD | TBD | DOC-03 | — | `check_report_sources.py` exit codes on a fixture report | unit | `experiments`: `pytest -q tests/test_check_report_sources.py` | ❌ W0 | ⬜ pending |
| TBD | TBD | TBD | DOC-03 | — | The real `docs/v1-report.md` resolves every number | real gate | `"$PY" experiments/check_report_sources.py check docs/v1-report.md --requirements .planning/REQUIREMENTS.md --verify-origins` | after 16, 17 | ⬜ pending |
| TBD | TBD | TBD | DOC-03 | T: barcode or path in demo output | Demo selection deterministic; no barcodes or paths | unit | `src/backend`: `pytest -q tests/test_demo_smoke.py` | ❌ W0 | ⬜ pending |
| TBD | TBD | TBD | DOC-04 | — | junit and vitest/Playwright parsers; record schema | unit | `src/backend`: `pytest -q tests/test_collect_test_counts.py` | ❌ W0 | ⬜ pending |
| TBD | TBD | TBD | DOC-04 | — | All suites green; counts recorded and re-checked | real gate | `"$PY" src/backend/scripts/collect_test_counts.py --out docs/test-counts.json`, then `--check docs/test-counts.json` | last | ⬜ pending |

*Status: ⬜ pending · ✅ green · ❌ red · ⚠️ flaky*

---

## Wave 0 Requirements

- [ ] `experiments/tests/test_benchmark_json_hygiene.py`: register the new schema names (`bottlenecks/1`, `api-latency/1`, `repro-run/1`, `demo-smoke/1`, `report-sources/1`, and the perf / inference-e2e schemas) with shape fixtures before any benchmark JSON is written (F-1).
- [ ] Test skeletons for every `❌ W0` row: `test_release.py`, `test_maintenance.py`, `test_report_sources.py` (`src/ai`); `test_check_report_sources.py` (`experiments`); `test_doctor.py`, `test_setup_scripts.py`, `test_no_path_leaks.py`, `test_route_id_validation.py`, `test_docs_consistency.py`, `test_collect_test_counts.py`, `test_demo_smoke.py` (`src/backend`).
- [ ] Fixtures: a fixture report and artefact set for `report_sources`; a fixture predictions file for `demo_smoke select`.
- [ ] Stub seams for Phase 17 `rag_run.*_payload` and Phase 14 `settings_factory.make_test_settings` (use the existing `conftest.py` `settings` fixture until Phase 14 lands).
- [ ] Baseline recording: the five suite counts and the failing `src/ai` test-id set at plan start.
- [ ] No framework install for the main suites; the `[rag-build]` install for a green `src/ai` suite is user-gated.

---

## Manual-Only Verifications

| Behavior | Requirement | Why Manual | Test Instructions |
|----------|-------------|------------|-------------------|
| `[rag-build]` install and constraints freeze | DOC-01, DOC-04 | New packages (bs4, lxml, pypdf) flagged SUS by the legitimacy audit on heuristics only; pypdf release is days old | Approve at a `checkpoint:human-verify`; two-pass freeze so the constraints file pins them (research F-7, A7) |
| Clean-venv reproduction on this machine | DOC-01 (R) | Needs the real pinned raw corpus and active real index (absent on this host, F-3), the GPU, and Ollama with digest-verified models | After the corpus lands (11-31 or a user copy), run `reproduce_v1.py`; `repro_v1.json` records each step's honesty level |
| Lint exemption vs U-7 for version-pinned files | DOC-01 | Editing `generation/safety/engine.py` changes `RULESET_SHA256` and re-opens Phase 17's freeze | User decision (research open question 1) |
| Final Vietnamese report review | DOC-03 | Wording, honesty levels and limitations read by a person | Read `docs/v1-report.md`: paper-vs-ours table, honesty levels, deviations P1–P11, limitations, demo script present; `check_report_sources.py` exits 0 |
| Live demo run | DOC-03 | Needs the running app, GPU, Ollama and the real index | `scripts/run_demo.sh`, then `demo_smoke.py run --profile demo`; follow the report §16 demo script |

---

## Validation Sign-Off

- [ ] All tasks have `<automated>` verify or Wave 0 dependencies
- [ ] Sampling continuity: no 3 consecutive tasks without automated verify
- [ ] Wave 0 covers all MISSING references
- [ ] No watch-mode flags
- [ ] Feedback latency < 30s
- [ ] `nyquist_compliant: true` set in frontmatter

**Approval:** pending
