---
phase: 18-hardening-packaging-final-documentation
plan: 01
subsystem: closure
tags: [closure, doc-01, exit-checklist, xr-06, r-46, invariants, closure-18-01, descope-2026-10-28]
status: complete

requires:
  - phase: 18-05
    provides: setup-script and doctor groundwork (ordering dependency)
  - phase: 18-14
    provides: scripts/bootstrap.sh
  - phase: 18-20
    provides: constraints file and complete main venv
  - phase: 18-30
    provides: docs/test-counts.json (the closure runs on the final docs tree)
provides:
  - "DOC-01 kept exit checklist recorded at level I (optional fresh-venv bootstrap skipped by the user)"
affects: [18-32, 18-02, DOC-01]

actuals:
  tokens: 6500
  tasks: 3
  commits: 1

key-files:
  created:
    - .planning/phases/18-hardening-packaging-final-documentation/18-01-SUMMARY.md
  modified: []

key-decisions:
  - "DOC-01 closes at I (scripts plus doctor), not R; R is recorded as not reached"
  - "Task 2 (2026-10-29): the user chose skip; no fresh-venv bootstrap was run"

requirements-completed: [DOC-01]  # at level I only; R not reached (scripted reproduction and profiling deferred 2026-10-28)

completed: 2026-10-29
---

# Phase 18 Plan 01: DOC-01 exit checklist at level I Summary

**Every kept DOC-01 exit item is green on the committed tree (release check ok, 268 backend, 178 src/ai (1 skipped) and 10 experiments tests passed, invariants hold); DOC-01 is recorded at I and R is recorded as not reached. The optional fresh-venv bootstrap was skipped by the user.**

## Scope

Task 1 only (the kept exit checklist run and recorded). This plan changes no repository file other than this SUMMARY. Run on branch `planning/v1-clinicgraphrag` at HEAD `444e6c4`, with a clean working tree before the run. Interpreter for all runs: `src/backend/.venv/bin/python` (Python 3.12.14, a cached runtime of another app; no `/usr/bin/python3.12` exists on this host). Ollama 0.32.4 was running (the release check's fingerprint probe is not a generation).

## Kept items (DOC-01 at I)

| # | Item | Command (cwd) | Result |
|---|------|---------------|--------|
| 1 | Release check, three D-03 checks (frozen tree, Phase 17 joint-freeze fingerprints rcfg/gcfg, identities: pipeline version, active index, weights sha256) | `python -m wsi_ai.release check --release experiments/configs/release_v1.yaml` (repo root) | exit 0; `{"ok": true, "issues": [], "frozen_tree_sha256": "8cfad94afd9c875569a164a24564191e426cb0cec4254aa513e72a823e87bfec"}` (equals `release_v1.yaml` `frozen_tree.sha256`) |
| 2 | Backend named tests (Phase 4 health, nested-dir discovery, cwd-independent scripts, no path leaks, malformed ids, route inventory, doctor, setup scripts, import guard) | `python -m pytest tests/test_api_slides.py tests/test_registry.py tests/test_no_path_leaks.py tests/test_route_id_validation.py tests/test_doctor.py tests/test_setup_scripts.py tests/test_import_guard.py` (`src/backend`) | 268 passed, 0 skipped, 0 failed (api_slides 8, doctor 21, import_guard 7, no_path_leaks 5, registry 12, route_id_validation 197, setup_scripts 18) |
| 3 | `test_release.py` | `python -m pytest tests/test_release.py` (`src/ai`) | 81 passed |
| 4 | `test_maintenance.py` | `python -m pytest tests/test_maintenance.py` (`src/ai`) | 15 passed |
| 5 | Phase 11 publication boundary (XR-06 / R-46 builder side): `test_knowledge_index_open.py::test_public_reader_rejects_tmp_and_verifying`, `::test_staged_and_public_share_check_functions`, `test_knowledge_index_build_runtime.py::test_crash_before_publish_never_exposes_completed_index` | `python -m pytest <the three node ids> -rA` (`src/ai`) | 6 passed (the crash test is parametrized: files_written, staged_verified, audits_passed, completed_written); whole files: test_knowledge_index_open.py 57 passed, test_knowledge_index_build_runtime.py 19 passed |
| 6 | Pinned-id tests (527fffca099d25b1, feat_4f087f39734f8c14) | `python -m pytest tests/test_contract_regression_pins.py -rA` (`src/ai`) | 6 passed, 1 skipped (see Invariants: the skip is NOT a pass) |
| 7 | `test_benchmark_json_hygiene.py` over the committed benchmark JSON (D-12..D-16, D-05) | `python -m pytest tests/test_benchmark_json_hygiene.py` (`experiments`) | 10 passed |

All pytest runs used `TMPDIR=/home/khangpt4/.cache/gsd-pytest-tmp` and the project's default addopts. The Task 1 `<verify>` chain was run as separate steps rather than one `&&` chain (to read each result); each step exited 0.

## Invariants (18-CONTEXT)

| Invariant | Evidence | Status |
|-----------|----------|--------|
| API import guard (`FORBIDDEN_MODULES`) | `tests/test_import_guard.py`: 7 passed (in item 2) | holds |
| Pin 527fffca099d25b1 (ResNet preprocessing fingerprint) | `test_resnet_preprocessing_fingerprint_pinned` PASSED | holds |
| Pin feat_4f087f39734f8c14 (CMU-1 feature id) | `test_cmu1_feature_id_from_literal_identity` PASSED (identity recomputed from literals); `test_cmu1_feature_id_real_cache` SKIPPED | holds from literals; the real-cache half is SKIPPED, not passed |
| `test_cmu1_feature_id_real_cache` skip reason | "CMU-1 feature cache not present on this host (`data/processed/slide_f1b85e66658ec8c9/features/feat_4f087f39734f8c14/feature_manifest.json`); re-run on the reference host with data/processed populated". `data/processed` holds 150 slide dirs after the restore, but `slide_f1b85e66658ec8c9` (CMU-1) is not among them | skipped, recorded honestly; same skip is counted in `docs/test-counts.json` (src/ai suite) |
| INFERENCE_PIPELINE_VERSION unchanged since Phase 9 | `git log -G'^INFERENCE_PIPELINE_VERSION' -- src/ai/wsi_ai/inference/results.py` lists only 8b2dd35 (Phase 3, introduction) and acd4954 "feat(09-02): bump ... to 1.1.0" (2026-10-18, the single Phase 9 bump); the code value is `"1.1.0"`, `release_v1.yaml` records `1.1.0` (release check identity check green) and `test_versions_pinned` asserts `== "1.1.0"` (PASSED) | holds |
| Vision `test_access_count` is 1 | read-only: `experiments/runs/20261021-0558_heldout_74321782/run_manifest.json` has `test_access_count: 1` (`test_access.access_index: 1`, `is_new: true`); the three `*.after.json` model cards show 1, the `*.before.json` show 0; `release_v1.yaml` `test_access_count: 1`. The run dir is git-ignored (`.gitignore:240`) and was only read | holds |
| Joint-freeze fingerprints | `rag_run.live_fingerprints()` probe returned `rcfg_0efc0e79c8e05666` and `gcfg_ac16b0b4dd72ccce`, equal to `release_v1.yaml`; `scfg_7ad9401e96066d35` is the value in `experiments/configs/eval_protocol_rag.frozen.json` (the release check's fingerprint comparison covers rcfg/gcfg) | holds |

## Deferred items (not checked in this plan; de-scope 2026-10-28)

| Original DOC-01 exit item | Owner plan(s) | Reason / decision it carried |
|---------------------------|---------------|------------------------------|
| `bottlenecks_v1.json` and `phase18_perf_v1.json` with the D-10 fix selection | 18-22, 18-23 | real-data profiling and fixes deferred; D-10 recorded as a deferred decision, not implemented in v1 |
| `api_latency_v1.json` and `inference_e2e_v1.json` at REAL-VERIFIED | 18-22 | profiling deferred |
| `repro_v1.json` with the D-25 reproduction-scope wording, its R05/R06 XR-06/XR-13 evidence and the "git diff since repro_v1" invariant | 18-15, 18-16, 18-31 | scripted clean-checkout reproduction deferred; D-25 recorded as a deferred decision; XR-13 / R-51 reproduction side (offline, read-only reproduction steps) never built; XR-06 reproduction side deferred (builder side is item 5 above) |
| ruff: 0 findings | 18-17, 18-18, 18-19, 18-33 | lint work deferred; the ruff gate is recorded non-gating by 18-30 |

## DOC-01 level

**DOC-01 is recorded at I** (setup scripted with `bootstrap.sh`, `run_demo.sh` and `freeze_constraints.py`, the constraints file and the doctor), because every kept item above holds.

**R is not reached.** Reason: scripted clean-checkout reproduction (18-15/18-16/18-31) and real-data profiling and fixes (18-22/18-23) deferred 2026-10-28. Nothing here claims DOC-01 above I.

## Flagged assumption (edge probe)

Edge-probe assumption (DOC-01, category unclassified, status unresolved, flagged): the edge probe could not classify DOC-01. Its boundary behaviour is covered by the named tests above (malformed ids, path leaks, dirty tree and busy GPU in the doctor and setup-script tests, the staged index). A reviewer should check manually that no further boundary case of "reproducible from a clean venv" was missed.

## Deviations from Plan

None. Every file named in the Task 1 verify chain exists. `test_health` (no data_dir) is `tests/test_api_slides.py::test_health`; `test_health_reports_app_version` is in the same file; `test_new_slide_in_nested_dir_is_discovered_without_restart` is in `tests/test_registry.py`; `test_get_responses_contain_no_filesystem_paths` is in `tests/test_no_path_leaks.py`; `test_every_path_parameter_rejects_malformed_ids` and `test_route_inventory_is_complete` are in `tests/test_route_id_validation.py`; `test_scripts_resolve_paths_independent_of_cwd` is in `tests/test_setup_scripts.py`.

## Host facts

- `docs/test-counts.json` (18-30) records the experiments suite with 2 host failures (the split-sha pins after the data/ restore), so DOC-04 is partly met. That is not a DOC-01 kept item; `test_benchmark_json_hygiene.py` is, and it passes (10).
- The venv Python 3.12.14 is a cached runtime of another app (`~/.cache/codex-runtimes/.../python3.12`); no `/usr/bin/python3.12` exists. This bears on the optional fresh-venv bootstrap (Task 3 precondition `command -v python3.12`).

## Known Stubs

None (no code written).

## Task 2 / Task 3: optional fresh-venv bootstrap

fresh-venv bootstrap: skipped

Task 2 reply (user, 2026-10-29): "Skip" (the plan default). Task 3 did not run: no scratch venv was created, nothing was installed, and src/backend/.venv is untouched. DOC-01 at I rests on the setup scripts, their tests (test_setup_scripts.py 18 passed) and the main-venv doctor (test_doctor.py 21 passed). A clean-venv install remains unproven on this host (no system python3.12; the venv runtime is another app's cached CPython 3.12.14).
