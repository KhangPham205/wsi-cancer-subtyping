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

Final task IDs and waves (planner, 2026-10-21). `T1..T3` ranges share one automated command.

| Task ID | Plan | Wave | Requirement | Threat Ref | Secure Behavior | Test Type | Automated Command | File Exists | Status |
|---------|------|------|-------------|------------|-----------------|-----------|-------------------|-------------|--------|
| 18-03-T1 | 18-03 | 1 | DOC-01 | T-18-03-01 | write_committed_json scans before writing; a bottlenecks/1 file written by the helper passes the Phase 4 guard | unit + guard | src/ai: `pytest -q tests/test_committed_json.py`; experiments: `pytest -q tests/test_benchmark_json_hygiene.py` | ❌ W0 | ⬜ pending |
| 18-03-T2 | 18-03 | 1 | DOC-01 (F-1) | T-18-03-01, T-18-03-02 | All eight Phase 18 schemas registered and scanned; `<repo>`-style placeholders rejected, `$REPO`-style accepted (user decision 2); `docs/test-counts.json` scanned | guard | experiments: `pytest -q tests/test_benchmark_json_hygiene.py` | ✅ register | ⬜ pending |
| 18-03-T3 | 18-03 | 1 | DOC-04 | — | Suite counts and failing-id baseline recorded (18-BASELINE.json) | baseline | `python -c` key assertion on 18-BASELINE.json | ❌ W0 | ⬜ pending |
| 18-04-T1, T2 | 18-04 | 1 | DOC-01 | T-18-04-01..04 | Frozen tree order-independent and path-sensitive; check names the changed file; fingerprint and weights drift reported; freeze touches only frozen_tree; demo block holds no slide id; no torch | unit | src/ai: `pytest -q tests/test_release.py` | ❌ W0 | ⬜ pending |
| 18-05-T1, T2 | 18-05 | 1 | DOC-01 | T-18-05-01, T-18-05-02 | prune-tmp allowlist only; young or locked skipped; symlinks never followed; du classes; no torch | unit | src/ai: `pytest -q tests/test_maintenance.py` | ❌ W0 | ⬜ pending |
| 18-06-T1 | 18-06 | 1 | DOC-01 | T-18-06-01 | `/api/health` has app_version and data_dir_ok, never data_dir | integration | src/backend: `pytest -q tests/test_api_slides.py -k health`; frontend `npx tsc --noEmit` | ✅ update | ⬜ pending |
| 18-06-T2 | 18-06 | 1 | DOC-01 | T-18-06-02 | Nested slide discovery without restart; cache reuse; bounded signature cost | unit | src/backend: `pytest -q tests/test_registry.py` | ✅ extend | ⬜ pending |
| 18-07-T1, T2 | 18-07 | 1 | DOC-01 | T-18-07-01 | Identities independent of `__version__` (F-8); installed metadata 1.0.0; frontend 1.0.0 | unit | src/ai: `pytest -q tests/test_version_identity_invariance.py` | ❌ W0 | ⬜ pending |
| 18-08-T1, T2 | 18-08 | 2 | DOC-01 | T-18-08-01..03 | No path, barcode or UUID in GET and error bodies; malformed ids never 500; route inventory complete (OpenAPI enumeration) | integration | src/backend: `pytest -q tests/test_no_path_leaks.py tests/test_route_id_validation.py` | ❌ W0 | ⬜ pending |
| 18-09-T1, T2 | 18-09 | 2 | DOC-01 | T-18-09-01..04 | doctor/1 schema and exit codes; no absolute paths; unknown WSI_* keys; GET-only Ollama probes; test doubles fail; no torch | unit | src/backend: `pytest -q tests/test_doctor.py` | ❌ W0 | ⬜ pending |
| 18-10-T1 | 18-10 | 2 | DOC-01 | T-18-10-04 | Triage marks missing artefacts not_measured with owner; budgets B1..B11 applied | unit | src/backend: `pytest -q tests/test_setup_scripts.py -k perf_triage` | ❌ W0 | ⬜ pending |
| 18-10-T2 | 18-10 | 2 | DOC-01 | T-18-10-01, T-18-10-03 | profile_api read-only snapshot check; guard-clean api-latency/1 on a synthetic app | smoke | src/backend: `pytest -q tests/test_profile_api.py` | ❌ W0 | ⬜ pending |
| 18-10-T3 | 18-10 | 2 | DOC-01 | T-18-10-02 | Inference e2e dry run: development partition only, role labels, no ids | smoke | experiments: `pytest -q tests/test_benchmark_inference_e2e.py` | ❌ W0 | ⬜ pending |
| 18-11-T1, T2 | 18-11 | 2 | DOC-03 | T-18-11-01..04 | Report sources: pointer, value, percent, honesty, unused/undefined, requirement coverage, forbidden content, acknowledgement, snapshot origins (user decision 3), no torch; CLI exit codes | unit | src/ai: `pytest -q tests/test_report_sources.py`; experiments: `pytest -q tests/test_check_report_sources.py` | ❌ W0 | ⬜ pending |
| 18-12-T1, T2 | 18-12 | 2 | DOC-04 | T-18-12-01..03 | junit/vitest/playwright parsers; test-counts/1 schema; --check drift; empty output is an error; fixed suite order; gate argv with the engine.py exemption (user decision 1) | unit | src/backend: `pytest -q tests/test_collect_test_counts.py` | ❌ W0 | ⬜ pending |
| 18-13-T1, T2 | 18-13 | 2 | DOC-03 | T-18-13-01..04 | D-44 selection deterministic; no barcodes or paths; roles + sha256 only (user decision 6); repro profile skips insight and PDF without --live-llm | unit | src/backend: `pytest -q tests/test_demo_smoke.py` | ❌ W0 | ⬜ pending |
| 18-14-T1..T3 | 18-14 | 3 | DOC-01 | T-18-14-01..04, T-18-14-SC | bootstrap quoting with spaces and 3.12 refusal; run_demo loopback only; constraints filter; CWD independence and relative WSI_* refusal | unit | src/backend: `pytest -q tests/test_setup_scripts.py` | ❌ W0 | ⬜ pending |
| 18-15-T1 | 18-15 | 4 | DOC-01 (XR-13 / R-51) | T-18-15-01, T-18-15-04 | R05 exactly sources validate + verify; real raw only as --raw-dir; temp knowledge-data/indexes; absolute WSI_* values; no check/fetch | unit | src/backend: `pytest -q tests/test_setup_scripts.py -k offline_readonly_temp_outputs` | ❌ W0 | ⬜ pending |
| 18-15-T2 | 18-15 | 4 | DOC-01 (XR-06 / R-46) | T-18-15-02, T-18-15-03 | R06 build -> public verify -> activate in temp -> retrieval open; no private staged validator; leftover staging fails R06 | unit | src/backend: `pytest -q tests/test_setup_scripts.py -k public_opener` | ❌ W0 | ⬜ pending |
| 18-16-T1..T3 | 18-16 | 5 | DOC-01 | T-18-16-01..05 | Dirty-tree and GPU-busy refusal; R09 temp eval-locks env (user decision 4); honesty rule; placeholders pass the guard | unit | src/backend: `pytest -q tests/test_setup_scripts.py` | ❌ W0 | ⬜ pending |
| 18-17-T1..T3 | 18-17 | 6 | DOC-01, DOC-04 | T-18-17-01..03 | Gate 0 on backend app and scripts and 10 wsi_ai files; no hashed or frozen file edited; version pins unchanged | static + unit | `ruff check --isolated --select F,B --ignore B008` on the touched paths; src/ai `pytest -q tests/test_generation_versions.py` | n/a | ⬜ pending |
| 18-18-T1..T3 | 18-18 | 7 | DOC-01, DOC-04 | T-18-18-01, T-18-18-02 | Knowledge and experiments clean; test collection unchanged; gate remainder exactly gold.py and versions.py | static | full gate with `--per-file-ignores` engine.py; remainder check | n/a | ⬜ pending |
| 18-19-T1, T3 | 18-19 | 8 | DOC-01 | T-18-19-01, T-18-19-02 | gold.py behaviour pinned, then changed only by the user's U-7 choice; gate remainder versions.py only | unit | src/ai: `pytest -q tests/test_gold_default_quote_file.py tests/test_eval_gold_set.py` | ❌ W0 | ⬜ pending |
| 18-19-T2 | 18-19 | 8 | DOC-01 | T-18-19-01 | U-7 decision (blocking-human checkpoint) | manual | — | n/a | ⬜ pending |
| 18-20-T1 | 18-20 | 9 | DOC-01, DOC-04 | T-18-SC | Package legitimacy approval for beautifulsoup4, lxml, pypdf (blocking-human; pypdf at least 14 days old) | manual | — | n/a | ⬜ pending |
| 18-20-T2 | 18-20 | 9 | DOC-01 | T-18-SC, T-18-20-01 | Two-pass constraints freeze; main venv equals the file; evaluated packages unchanged | install | grep pins + diff of freeze_constraints --dry-run against the file | after U approval | ⬜ pending |
| 18-20-T3 | 18-20 | 9 | DOC-04 (XR-06) | T-18-20-03 | src/ai suite 0 failed; Phase 11 publication-boundary tests green | unit | src/ai: `pytest -q` | ✅ | ⬜ pending |
| 18-21-T1, T2 | 18-21 | 10 | DOC-01 | T-18-21-01..04 | Release check on the real tree; no skipped release test; frozen-file lint edit with freeze --reason; gate 0 | real gate | `python -m wsi_ai.release check --release experiments/configs/release_v1.yaml` | after 16-02, 17-04, 11-31 | ⬜ pending |
| 18-22-T1..T3 | 18-22 | 11 | DOC-01 | T-18-22-01..03 | api_latency_v1 and inference_e2e_v1 REAL-VERIFIED; every budget row has a verdict | real gate | JSON assertions + experiments `pytest -q tests/test_benchmark_json_hygiene.py` | after 14, 15, 17 | ⬜ pending |
| 18-23-T1, T2 | 18-23 | 12 | DOC-01 | T-18-23-01..03 | At most 3 kept fixes with >= 10% median improvement and D-04 equivalence; release check green | real gate | release check + phase18_perf_v1.json assertion + backend suite | after 18-22 | ⬜ pending |
| 18-24-T1, T2 | 18-24 | 13 | DOC-02 | T-18-24-01 | Every route and wsi_ai package documented | unit | src/backend: `pytest -q tests/test_docs_consistency.py` | ❌ W0 | ⬜ pending |
| 18-25-T1..T3 | 18-25 | 14 | DOC-02 | T-18-25-01, T-18-25-02 | DEV_GUIDE mirrors reproduce_v1.STEPS; every setting, WSI key and error code documented | unit | src/backend: `pytest -q tests/test_docs_consistency.py` | ✅ extend | ⬜ pending |
| 18-26-T1, T2 | 18-26 | 15 | DOC-02 | T-18-26-01 | ADR numbers unique and contiguous; references resolve; R-01..R-52 table (user decision 5) | unit | src/backend: `pytest -q tests/test_docs_consistency.py -k adr` | ✅ extend | ⬜ pending |
| 18-27-T1, T3 | 18-27 | 13 | DOC-03 | T-18-27-01..03 | Demo selection round-trips via sha256; demo block roles only; rehearsal record passes | real gate | demo_smoke select --verify-release; release check; demo_smoke_v1.json assertion | after 16-02, 14, 15 | ⬜ pending |
| 18-27-T2 | 18-27 | 13 | DOC-03 | T-18-27-02 | U-3 demo slide confirmation (blocking-human) | manual | — | n/a | ⬜ pending |
| 18-28-T1 | 18-28 | 16 | DOC-02 | — | U-4 keep or remove the tracked paper PDF | manual | — | n/a | ⬜ pending |
| 18-28-T2, T3 | 18-28 | 16 | DOC-02 | T-18-28-01..03 | README notices and licences; relative links; no absolute paths, barcodes or UUIDs in docs | unit | src/backend: `pytest -q tests/test_docs_consistency.py`; src/ai `pytest -q tests/test_datasets_docs.py` | ✅ extend | ⬜ pending |
| 18-29-T1, T2 | 18-29 | 17 | DOC-03 | T-18-29-01..04 | Every report number resolves to a tracked artefact or a verified snapshot origin; 22 headings present | real gate | `python experiments/check_report_sources.py check docs/v1-report.md --requirements .planning/REQUIREMENTS.md --verify-origins` | after 16, 17 | ⬜ pending |
| 18-30-T1, T2 | 18-30 | 18 | DOC-04 | T-18-30-01, T-18-30-02 | Counts recorded from the complete main venv (user decision 7); quotes equal the record | real gate | `python src/backend/scripts/collect_test_counts.py --out docs/test-counts.json`; docs tests | after 18-20 | ⬜ pending |
| 18-31-T1 | 18-31 | 19 | DOC-01 | T-18-31-03 | U-1 reproduction approval and flags (blocking-human) | manual | — | n/a | ⬜ pending |
| 18-31-T2, T3 | 18-31 | 19 | DOC-01 (R; XR-06, XR-13) | T-18-31-01..04 | Clean-checkout reproduction REAL-VERIFIED; R05/R06 evidence; IDs equal the release | real gate | `python src/backend/scripts/reproduce_v1.py --clone-to "$HOME/wsi-repro-v1" --data-root "$REPO/data" --out experiments/benchmarks/repro_v1.json` + record assertions | after F-3 resolved, U-1 | ⬜ pending |
| 18-01-T1 | 18-01 | 20 | DOC-01 | T-18-01-01, T-18-01-02 | DOC-01 exit checklist, review findings and invariants on the committed tree | closure | the 18-01 Task 1 verify chain | ✅ | ⬜ pending |
| 18-01-T2 | 18-01 | 20 | DOC-01 | — | U-5 keep or recreate the main venv | manual | — | n/a | ⬜ pending |
| 18-32-T1, T2 | 18-32 | 21 | DOC-03, DOC-01, DOC-02 | T-18-32-01, T-18-32-02 | Report sections 12 and 15 traced; final levels; demo rehearsal as end-of-phase human check | real gate + human-check | report checker with --verify-origins; docs tests | after 18-31 | ⬜ pending |
| 18-02-T1 | 18-02 | 22 | DOC-02 | T-18-02-02 | U-2 user updates the two .env.example files | manual | — | n/a | ⬜ pending |
| 18-02-T2 | 18-02 | 22 | DOC-02, DOC-03, DOC-04 | T-18-02-01, T-18-02-03 | Final-commit `collect_test_counts.py --check`; 14 docs tests none skipped; report checker; U-9 review as end-of-phase human check | closure | the 18-02 Task 2 verify chain | ✅ | ⬜ pending |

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
