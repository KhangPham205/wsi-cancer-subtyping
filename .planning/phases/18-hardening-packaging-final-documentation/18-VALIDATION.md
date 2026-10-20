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
| **Full suite command** | the five `AGENTS.md` commands, sequentially, `src/ai` alone: `cd "$REPO/src/backend" && .venv/bin/python -m pytest` ; `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest` ; `cd "$REPO/experiments" && ../src/backend/.venv/bin/python -m pytest tests` (≈ 14 min) ; `cd "$REPO/src/frontend" && npx vitest run && npx tsc --noEmit && npx vite build` ; `cd "$REPO/src/frontend" && npx playwright test` (build first; ports 8000, 8001, 4173, 4174 free) — plus the D-17 ruff gate (`collect_test_counts.RUFF_GATE_ARGV`: the engine.py exemption of user decision 1 as two `--per-file-ignores` flags, one per rule code; ruff 0.16.8 refuses a comma-joined code list) and `"$PY" -m wsi_ai.release check --release experiments/configs/release_v1.yaml` |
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

### Closure gates (accepted exceptions to the 30 s target)

These verify commands intentionally run whole suites or real-data measurements; they are labelled in their plans
and are never the per-task loop. While iterating, use the task's own test file.

- 18-03 Task 3: the five-suite baseline (≈ 14+ min), alone in wave 1.
- 18-17 Task 1: the whole backend suite (wave-level check).
- 18-20 Task 3: the whole `src/ai` suite after the `[rag-build]` install (also re-proves deferred EQUIV tests).
- 18-23 Task 3: D-04 evidence on real data plus the backend suite.
- 18-30 Tasks 1-2: `collect_test_counts.py` over every suite (quick loop: `pytest -q tests/test_docs_consistency.py -k quoted_test_counts`).
- 18-01 Task 1 and 18-02 Task 2: the DOC exit chains; 18-02 Task 3 re-runs `collect_test_counts.py --check` only after a venv recreate (U-5).

---

## Per-Task Verification Map

Final task IDs and waves (planner, 2026-10-21; revised for checker iteration 1). `T1..T3` ranges share one automated
command. Rows marked "closure gate" intentionally exceed the 30 s latency target (see Closure gates below).

| Task ID | Plan | Wave | Requirement | Threat Ref | Secure Behavior | Test Type | Automated Command | File Exists | Status |
|---------|------|------|-------------|------------|-----------------|-----------|-------------------|-------------|--------|
| 18-03-T1 | 18-03 | 1 | DOC-01 | T-18-03-01 | write_committed_json scans before writing; a bottlenecks/1 file written by the helper passes the Phase 4 guard | unit + guard | src/ai: `pytest -q tests/test_committed_json.py`; experiments: `pytest -q tests/test_benchmark_json_hygiene.py` | ❌ W0 | ⬜ pending |
| 18-03-T2 | 18-03 | 1 | DOC-01 (F-1) | T-18-03-01, T-18-03-02 | All eight Phase 18 schemas registered and scanned; `<repo>`-style placeholders rejected, `$REPO`-style accepted (user decision 2); `docs/test-counts.json` scanned; `active_test_doubles` is the single test-double definition (R-32) | guard + unit | experiments: `pytest -q tests/test_benchmark_json_hygiene.py`; src/ai: `pytest -q tests/test_committed_json.py` | ✅ register | ⬜ pending |
| 18-03-T3 | 18-03 | 1 | DOC-04 | — | Suite counts and failing-id baseline recorded (18-BASELINE.json) with 18-03 alone in wave 1 (no sibling reinstall or test run) | baseline (closure-style) | `python -c` key assertion on 18-BASELINE.json | ❌ W0 | ⬜ pending |
| 18-04-T1, T2 | 18-04 | 2 | DOC-01 | T-18-04-01..04 | Frozen tree over git-tracked files only (untracked/ignored files never change it), order-independent and path-sensitive; check names the changed file; fingerprint and weights drift reported; freeze touches only frozen_tree; identity-adjacent knowledge/retrieval modules in DEFAULT_FROZEN_PATTERNS; demo block holds no slide id; no torch | unit | src/ai: `pytest -q tests/test_release.py` | ❌ W0 | ⬜ pending |
| 18-05-T1, T2 | 18-05 | 2 | DOC-01 | T-18-05-01, T-18-05-02 | prune-tmp allowlist only; young or locked skipped; symlinks never followed; du classes; no torch | unit | src/ai: `pytest -q tests/test_maintenance.py` | ❌ W0 | ⬜ pending |
| 18-06-T1 | 18-06 | 2 | DOC-01 | T-18-06-01 | `/api/health` has app_version and data_dir_ok, never data_dir | integration | src/backend: `pytest -q tests/test_api_slides.py -k health`; frontend `npx tsc --noEmit` | ✅ update | ⬜ pending |
| 18-06-T2 | 18-06 | 2 | DOC-01 | T-18-06-02 | Nested slide discovery without restart; cache reuse; bounded signature cost | unit | src/backend: `pytest -q tests/test_registry.py` | ✅ extend | ⬜ pending |
| 18-07-T1, T2 | 18-07 | 2 | DOC-01 | T-18-07-01, T-18-07-02 | Identities independent of `__version__` (F-8); installed metadata 1.0.0; frontend 1.0.0; reinstall only when nothing else uses the venv | unit | src/ai: `pytest -q tests/test_version_identity_invariance.py` | ❌ W0 | ⬜ pending |
| 18-10-T1 | 18-10 | 2 | DOC-01 | T-18-10-04 | Triage marks missing artefacts not_measured with owner; budgets B1..B11 applied | unit | src/backend: `pytest -q tests/test_setup_scripts.py -k perf_triage` | ❌ W0 | ⬜ pending |
| 18-10-T2 | 18-10 | 2 | DOC-01 | T-18-10-01, T-18-10-03, T-18-10-05 | profile_api read-only snapshot check; guard-clean api-latency/1 on a synthetic app; real mode refuses with any test double (no .env read) | smoke | src/backend: `pytest -q tests/test_profile_api.py` | ❌ W0 | ⬜ pending |
| 18-10-T3 | 18-10 | 2 | DOC-01 | T-18-10-02, T-18-10-05 | Inference e2e dry run: development partition only, role labels, no ids; real run refuses with any test double | smoke | experiments: `pytest -q tests/test_benchmark_inference_e2e.py` | ❌ W0 | ⬜ pending |
| 18-11-T1, T2 | 18-11 | 2 | DOC-03 | T-18-11-01..04 | Report sources: pointer, value, percent, honesty, unused/undefined, requirement coverage, forbidden content, acknowledgement, snapshot origins (user decision 3), no torch; CLI exit codes | unit | src/ai: `pytest -q tests/test_report_sources.py`; experiments: `pytest -q tests/test_check_report_sources.py` | ❌ W0 | ⬜ pending |
| 18-12-T1, T2 | 18-12 | 2 | DOC-04 | T-18-12-01..04 | junit/vitest/playwright parsers; test-counts/1 schema; --check drift; empty output is an error; fixed suite order; gate argv with the engine.py exemption (user decision 1), one `--per-file-ignores` per rule code, accepted by the installed ruff (`test_ruff_gate_argv_is_accepted_by_ruff`); skip reasons normalised (placeholders, [path], [id], 160 chars) | unit | src/backend: `pytest -q tests/test_collect_test_counts.py` | ❌ W0 | ⬜ pending |
| 18-08-T1, T2 | 18-08 | 3 | DOC-01 | T-18-08-01..03 | No path, barcode or UUID in GET and error bodies; malformed ids never 500; route inventory complete (OpenAPI enumeration) | integration | src/backend: `pytest -q tests/test_no_path_leaks.py tests/test_route_id_validation.py` | ❌ W0 | ⬜ pending |
| 18-09-T1, T2 | 18-09 | 3 | DOC-01 | T-18-09-01..04 | doctor/1 schema and exit codes; no absolute paths; unknown WSI_* keys; GET-only Ollama probes; test doubles fail through `committed_json.active_test_doubles`; no torch | unit | src/backend: `pytest -q tests/test_doctor.py` | ❌ W0 | ⬜ pending |
| 18-13-T1, T2 | 18-13 | 3 | DOC-03 | T-18-13-01..04 | D-44 selection deterministic; no barcodes or paths; roles + sha256 only (user decision 6); repro profile skips insight and PDF without --live-llm | unit | src/backend: `pytest -q tests/test_demo_smoke.py` | ❌ W0 | ⬜ pending |
| 18-14-T1..T3 | 18-14 | 4 | DOC-01 | T-18-14-01..04, T-18-14-SC | bootstrap quoting with spaces, 3.12 refusal and default extras = every declared extra (rag-build included); run_demo loopback only; constraints filter; CWD independence and relative WSI_* refusal | unit | src/backend: `pytest -q tests/test_setup_scripts.py` | ❌ W0 | ⬜ pending |
| 18-15-T1 | 18-15 | 5 | DOC-01 (XR-13 / R-51) | T-18-15-01, T-18-15-04 | R05 exactly sources validate + verify; real raw only as --raw-dir; temp knowledge-data/indexes; proxy tripwire; absolute WSI_* values; per-step environment table R01..R12; no check/fetch | unit | src/backend: `pytest -q tests/test_setup_scripts.py -k offline_readonly_temp_outputs` | ❌ W0 | ⬜ pending |
| 18-15-T2 | 18-15 | 5 | DOC-01 (XR-06 / R-46) | T-18-15-02, T-18-15-03 | R06 build -> public verify -> activate in temp -> retrieval open; no private staged validator; leftover staging fails R06 | unit | src/backend: `pytest -q tests/test_setup_scripts.py -k public_opener` | ❌ W0 | ⬜ pending |
| 18-16-T1..T3 | 18-16 | 6 | DOC-01 | T-18-16-01..05 | Dirty-tree and GPU-busy refusal; R09 temp eval-locks env (user decision 4); R03/R04/R07/R08/R10 envs at the real read-only dirs; R07 status-log deviation recorded; honesty rule; placeholders pass the guard | unit | src/backend: `pytest -q tests/test_setup_scripts.py` | ❌ W0 | ⬜ pending |
| 18-17-T1..T3 | 18-17 | 7 | DOC-01, DOC-04 | T-18-17-01..03 | Gate 0 on backend app and scripts and 8 wsi_ai files; no hash-pinned file edited; retrieval/selection.py edit passes EQUIV (golden EvidencePacks byte-identical); version pins unchanged | static + unit | `ruff check --isolated --select F,B --ignore B008` on the touched paths; src/ai `pytest -q tests/test_generation_versions.py`; `-k "retrieval or generation"` subset check vs baseline | n/a | ⬜ pending |
| 18-18-T1, T2 | 18-18 | 8 | DOC-01, DOC-04 | T-18-18-01..03 | Knowledge package clean; pinned modules re-pinned with every version value unchanged (D-03 byte-edit rule); EQUIV (version pins, identity, golden packs, owning tests) no new failing id | static + unit | ruff over `src/ai/wsi_ai/knowledge`; src/ai `pytest -q tests -k "knowledge or golden_packs"` subset check vs baseline; pin-value comparison with the baseline commit | n/a | ⬜ pending |
| 18-33-T1, T2 | 18-33 | 8 | DOC-01, DOC-04 | T-18-33-01, T-18-33-02 | Experiments spikes and tests clean; test collection unchanged; conftest.py untouched | static + unit | ruff over `experiments`; experiments `pytest -q` on the touched test files | n/a | ⬜ pending |
| 18-19-T1, T3 | 18-19 | 9 | DOC-01 | T-18-19-01, T-18-19-02 | Gate remainder exactly gold.py and versions.py before the decision; gold.py behaviour pinned, then changed only by the user's U-7 choice; remainder versions.py only afterwards | static + unit | full gate remainder check; src/ai: `pytest -q tests/test_gold_default_quote_file.py tests/test_eval_gold_set.py` | ❌ W0 | ⬜ pending |
| 18-19-T2 | 18-19 | 9 | DOC-01 | T-18-19-01 | U-7 decision (blocking-human checkpoint) | manual | — | n/a | ⬜ pending |
| 18-20-T1 | 18-20 | 10 | DOC-01, DOC-04 | T-18-SC | Package legitimacy approval for beautifulsoup4, lxml, pypdf (blocking-human; pypdf at least 14 days old) | manual | — | n/a | ⬜ pending |
| 18-20-T2 | 18-20 | 10 | DOC-01 | T-18-SC, T-18-20-01 | Two-pass constraints freeze; main venv equals the file; evaluated packages unchanged | install | grep pins + diff of freeze_constraints --dry-run against the file | after U approval | ⬜ pending |
| 18-20-T3 | 18-20 | 10 | DOC-04 (XR-06) | T-18-20-03 | src/ai suite 0 failed (also re-proves the EQUIV tests deferred by 18-17/18-18); Phase 11 publication-boundary tests green | unit (closure-style) | src/ai: `pytest -q` | ✅ | ⬜ pending |
| 18-21-T1 | 18-21 | 11 | DOC-01 | T-18-21-01, T-18-21-05 | Release assembled from real artefacts; preview freeze and check outside the repository; clean tree | real gate | `python -m wsi_ai.release check --release "${TMPDIR:-/tmp}/wsi-18-21-release-preview.yaml"` | after 16-02, 17-04, 11-31 | ⬜ pending |
| 18-21-T2 | 18-21 | 11 | DOC-01 | T-18-21-05 | User reviews release values and the frozen-tree preview before the first freeze (blocking) | manual | — | n/a | ⬜ pending |
| 18-21-T3 | 18-21 | 11 | DOC-01 | T-18-21-01..04 | Committed freeze; no skipped release test; frozen-file lint edit with freeze --reason; exemption history entry; gate 0 | real gate | `python -m wsi_ai.release check --release experiments/configs/release_v1.yaml` + test_release.py with no SKIPPED + full gate | after T2 | ⬜ pending |
| 18-22-T1..T3 | 18-22 | 12 | DOC-01 | T-18-22-01..03 | api_latency_v1 and inference_e2e_v1 REAL-VERIFIED with no test double active; every budget row has a verdict | real gate | JSON assertions + experiments `pytest -q tests/test_benchmark_json_hygiene.py` | after 14, 15, 17 | ⬜ pending |
| 18-23-T1 | 18-23 | 13 | DOC-01 | T-18-23-03 | Ranked, bounded candidate selection recorded before any code change | real gate | phase18_perf_v1.json assertion + guard | after 18-22 | ⬜ pending |
| 18-23-T2 | 18-23 | 13 | DOC-01 | T-18-23-03 | User approves the selected fixes (or none) before any code change (blocking) | manual | — | n/a | ⬜ pending |
| 18-23-T3 | 18-23 | 13 | DOC-01 | T-18-23-01..04 | At most 3 kept fixes with >= 10% median improvement and enumerated D-04 equivalence (identical, or vision within 1e-6); one freeze history entry per kept fix; release check green | real gate (closure-style) | release check + phase18_perf_v1.json assertion + backend suite | after T2 | ⬜ pending |
| 18-24-T1, T2 | 18-24 | 14 | DOC-02 | T-18-24-01 | Every route and wsi_ai package documented | unit | src/backend: `pytest -q tests/test_docs_consistency.py` | ❌ W0 | ⬜ pending |
| 18-27-T1, T3 | 18-27 | 14 | DOC-03 | T-18-27-01..03 | Demo selection from the 16-02 run's test/predictions.jsonl round-trips via sha256; demo block roles only; rehearsal record passes; real-store snapshot before prepare gives the undo inventory (role labels only) | real gate | demo_smoke select --verify-release; release check; demo_smoke_v1.json assertion | after 16-02, 14, 15 | ⬜ pending |
| 18-27-T2 | 18-27 | 14 | DOC-03 | T-18-27-02 | U-3 demo slide confirmation (blocking-human) | manual | — | n/a | ⬜ pending |
| 18-25-T1..T3 | 18-25 | 15 | DOC-02 | T-18-25-01, T-18-25-02 | DEV_GUIDE mirrors reproduce_v1.STEPS; every setting, WSI key and error code documented; the gate command shows both engine.py `--per-file-ignores` flags (T2 grep) | unit | src/backend: `pytest -q tests/test_docs_consistency.py` | ✅ extend | ⬜ pending |
| 18-26-T1, T2 | 18-26 | 16 | DOC-02 | T-18-26-01 | ADR numbers unique and contiguous; references resolve; R-01..R-52 table (user decision 5) | unit | src/backend: `pytest -q tests/test_docs_consistency.py -k adr` | ✅ extend | ⬜ pending |
| 18-28-T1 | 18-28 | 17 | DOC-02 | — | U-4 keep or remove the tracked paper PDF | manual | — | n/a | ⬜ pending |
| 18-28-T2, T3 | 18-28 | 17 | DOC-02 | T-18-28-01..03 | README notices and licences; relative links; no absolute paths, barcodes or UUIDs in docs; no suite count outside the marked dev-commands block of AGENTS.md | unit | src/backend: `pytest -q tests/test_docs_consistency.py`; src/ai `pytest -q tests/test_datasets_docs.py` | ✅ extend | ⬜ pending |
| 18-29-T1, T2 | 18-29 | 18 | DOC-03 | T-18-29-01..04 | Header, 22 headings, status table, section 3 and sections 1-2, 4-11 and the closing section trace every number to a tracked artefact or a verified snapshot origin (exit 1 only for Appendix B coverage left to 18-34) | real gate | `python experiments/check_report_sources.py check docs/v1-report.md --requirements .planning/REQUIREMENTS.md --verify-origins` (exit <= 1) | after 16, 17 | ⬜ pending |
| 18-34-T1, T2 | 18-34 | 19 | DOC-03 | T-18-34-01..03 | Sections 13, 14, 16, 17 and Appendices B and C; all 96 REQ-IDs once; checker exit 0 with origin verification; 13 docs tests | real gate | same checker command (exit 0); src/backend `pytest -q tests/test_docs_consistency.py` | after 18-29 | ⬜ pending |
| 18-30-T1, T2 | 18-30 | 20 | DOC-04 | T-18-30-01, T-18-30-02 | Counts recorded from the complete main venv (user decision 7); quotes equal the record; no unmarked count in AGENTS.md | real gate (closure gate) | `python src/backend/scripts/collect_test_counts.py --out docs/test-counts.json`; docs tests | after 18-20 | ⬜ pending |
| 18-31-T1 | 18-31 | 21 | DOC-01 | T-18-31-03 | U-1 reproduction approval and flags (blocking-human) | manual | — | n/a | ⬜ pending |
| 18-31-T2, T3 | 18-31 | 21 | DOC-01 (R; XR-06, XR-13) | T-18-31-01..04 | Clean-checkout reproduction REAL-VERIFIED; R05/R06 evidence; IDs equal the release | real gate | `python src/backend/scripts/reproduce_v1.py --clone-to "$HOME/wsi-repro-v1" --data-root "$REPO/data" --out experiments/benchmarks/repro_v1.json` + record assertions | after F-3 resolved, U-1 | ⬜ pending |
| 18-01-T1 | 18-01 | 22 | DOC-01 | T-18-01-01, T-18-01-02 | DOC-01 exit checklist, review findings and invariants on the committed tree; the plan completes only at R, otherwise stops with the lower level recorded | closure gate | the 18-01 Task 1 verify chain | ✅ | ⬜ pending |
| 18-32-T1, T2 | 18-32 | 23 | DOC-03, DOC-01, DOC-02 | T-18-32-01, T-18-32-02 | Report sections 12 and 15 traced; final levels; demo rehearsal as end-of-phase human check | real gate + human-check | report checker with --verify-origins; docs tests | after 18-31 | ⬜ pending |
| 18-02-T1 | 18-02 | 24 | DOC-02 | T-18-02-02 | U-2 user updates the two .env.example files | manual | — | n/a | ⬜ pending |
| 18-02-T2 | 18-02 | 24 | DOC-02, DOC-03, DOC-04 | T-18-02-01, T-18-02-03 | Final-commit `collect_test_counts.py --check`; 14 docs tests none skipped; report checker; U-9 review as end-of-phase human check | closure gate | the 18-02 Task 2 verify chain | ✅ | ⬜ pending |
| 18-02-T3 | 18-02 | 24 | DOC-04 | T-18-02-04 | U-5 keep or recreate the main venv, asked last; after a recreate doctor install scope and `collect_test_counts.py --check` re-run in the new venv | manual + closure gate | doctor `--scope install` (pkg.extras.ml and .rag ok, .report ok or skip; doctor has no rag-build check); `import bs4, lxml.etree, pypdf`; `collect_test_counts.py --check docs/test-counts.json` (full src/ai suite = rag-build proof; only after "recreated") | n/a | ⬜ pending |

*Status: ⬜ pending · ✅ green · ❌ red · ⚠️ flaky*

---

## Wave 0 Requirements

- [ ] `experiments/tests/test_benchmark_json_hygiene.py`: register the new schema names (`bottlenecks/1`, `api-latency/1`, `repro-run/1`, `demo-smoke/1`, `report-sources/1`, and the perf / inference-e2e schemas) with shape fixtures before any benchmark JSON is written (F-1).
- [ ] Test skeletons for every `❌ W0` row: `test_release.py`, `test_maintenance.py`, `test_report_sources.py` (`src/ai`); `test_check_report_sources.py` (`experiments`); `test_doctor.py`, `test_setup_scripts.py`, `test_no_path_leaks.py`, `test_route_id_validation.py`, `test_docs_consistency.py`, `test_collect_test_counts.py`, `test_demo_smoke.py` (`src/backend`).
- [ ] Fixtures: a fixture report and artefact set for `report_sources`; a fixture predictions file for `demo_smoke select`.
- [ ] Stub seams for Phase 17 `rag_run.*_payload` and Phase 14 `settings_factory.make_test_settings` (use the existing `conftest.py` `settings` fixture until Phase 14 lands).
- [ ] Baseline recording: the five suite counts and the failing `src/ai` test-id set at plan start.
- [ ] No framework install for the main suites; the `[rag-build]` install for a green `src/ai` suite is user-gated.
- [ ] Tests added in the 2026-10-21 revision: `test_active_test_doubles_detects_each_switch` (`src/ai`), `test_frozen_tree_ignores_untracked_and_ignored_files` (`src/ai`), `test_skip_reasons_are_normalized_and_guard_clean`, `test_profile_api_refuses_real_mode_with_test_doubles`, `test_real_data_steps_use_real_readonly_dirs` (`src/backend`), `test_benchmark_inference_e2e_refuses_with_test_doubles` (`experiments`).

---

## Manual-Only Verifications

| Behavior | Requirement | Why Manual | Test Instructions |
|----------|-------------|------------|-------------------|
| `[rag-build]` install and constraints freeze | DOC-01, DOC-04 | New packages (bs4, lxml, pypdf) flagged SUS by the legitimacy audit on heuristics only; pypdf release is days old | Approve at a `checkpoint:human-verify`; two-pass freeze so the constraints file pins them (research F-7, A7) |
| Clean-venv reproduction on this machine | DOC-01 (R) | Needs the real pinned raw corpus and active real index (absent on this host, F-3), the GPU, and Ollama with digest-verified models | After the corpus lands (11-31 or a user copy), run `reproduce_v1.py`; `repro_v1.json` records each step's honesty level |
| Lint exemption vs U-7 for version-pinned files | DOC-01 | Editing `generation/safety/engine.py` changes `RULESET_SHA256` and re-opens Phase 17's freeze | Resolved: user decision 1 (exemption). Phase 11 source-pinned knowledge modules follow the D-03 byte-edit rule in 18-18 (re-pin, values unchanged; planner choice flagged for the user) |
| First release freeze | DOC-01 | Binds every later frozen-file edit to a history entry | 18-21 Task 2: review the preview check output and values before the committed freeze |
| Performance fix selection | DOC-01 | Kept fixes change shipped bytes after the evaluation | 18-23 Task 2: approve the selected fixes (or none) before any code change |
| U-5 keep or recreate the main venv | DOC-04 | Recreating changes the environment the counts were recorded in | 18-02 Task 3, last in the phase; after a recreate the agent re-runs doctor install scope and `collect_test_counts.py --check` |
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
