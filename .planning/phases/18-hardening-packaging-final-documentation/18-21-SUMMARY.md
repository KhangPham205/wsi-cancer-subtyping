---
phase: 18-hardening-packaging-final-documentation
plan: 21
subsystem: release
tags: [release-freeze, d-01, d-02, d-03, d-17, user-decision-1, r-29, pitfall-15, live-fingerprints]

requires:
  - phase: 18-04
    provides: wsi_ai.release (compute_frozen_tree, freeze_release, check_release, CLI check|freeze)
  - phase: 18-20
    provides: the green src/ai suite and the constraints file the freeze sits on
  - phase: 16-02
    provides: the evaluated model cards and the vision held-out lock (test_access_count 1)
  - phase: 17-08
    provides: rag_run.compute_fingerprints / live_generation_identity (the live rcfg/gcfg derivation)
  - phase: 17-40
    provides: the joint freeze 48fcac9 (rcfg_0efc0e79c8e05666, gcfg_ac16b0b4dd72ccce)
provides:
  - experiments/configs/release_v1.yaml (schema release/1, v1.0.0, frozen tree 8cfad94a... over 114 files, two history entries)
  - wsi_ai.evaluation.rag_run.live_fingerprints() (no-argument; the release check-2 probe now resolves)
  - rag_run.rcfg_identity / tuned_retriever_config / live_ollama_version (one rcfg derivation shared with the freeze and the preflight)
affects: [18-27 demo block, 18-22 and later (every frozen-file edit now needs freeze --reason), 18-28 docs]

actuals:
  tokens: 9300   # chars/4 over this run's diff (cfcfcd7..HEAD, 37374 chars); Task 1 left no repository diff
  tasks: 3
  commits: 3

tech-stack:
  added: []
  patterns:
    - "one rcfg derivation (rag_run.rcfg_identity) shared by the freeze, the retrieval preflight and the release probe"
    - "a live probe never defaults: a missing index, freeze file or unreachable Ollama raises and the release check reports unavailable (owner ...)"

key-files:
  created:
    - experiments/configs/release_v1.yaml
    - src/ai/tests/test_eval_rag_live_fingerprints.py
  modified:
    - src/ai/wsi_ai/evaluation/rag_run.py
    - src/ai/wsi_ai/release.py
    - experiments/eval_rag_cmds/retrieval.py
    - experiments/eval_rag_cmds/freeze.py

key-decisions:
  - "Add a no-argument rag_run.live_fingerprints() (user choice 'Add live_fingerprints (Recommended)') instead of editing check 2 or reporting it as unavailable"
  - "Reuse, not re-derive: rcfg_identity and tuned_retriever_config moved into rag_run; retrieval._rcfg/_base_config and freeze._rcfg_block now call them"
  - "The live probe reads the committed freeze file's retrieval.tuned_params (as the preflight does) and raises without it; it never falls back to code defaults"

requirements-completed: [DOC-01]

coverage:
  - id: D1
    description: "experiments/configs/release_v1.yaml is created from real artefacts (registry == Phase 16 == file weights sha256, pipeline 1.1.0, LLM and embedder digests, index, rcfg/gcfg from the joint block, cohort sha256, test_access_count 1), frozen over 114 files and committed; wsi_ai.release check exits 0 with all three checks"
    requirement: DOC-01
    verification:
      - kind: other
        ref: "python -m wsi_ai.release check --release experiments/configs/release_v1.yaml -> {ok: true, issues: [], frozen_tree_sha256: 8cfad94a...bfec}, exit 0"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_release.py::test_frozen_tree_matches_release (runs, not skipped)"
        status: pass
    human_judgment: false
  - id: D2
    description: "rag_run.live_fingerprints() recomputes rcfg/gcfg from the active index, the frozen tuned params, GenerationSettings and the Ollama version; on this host it equals the joint block of 48fcac9"
    requirement: DOC-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_rag_live_fingerprints.py (9 tests: joint-block equality, tuned params, Ollama version, missing index/freeze/unreachable Ollama, release probe)"
        status: pass
      - kind: other
        ref: "live_fingerprints() on the real host -> rcfg_0efc0e79c8e05666, gcfg_ac16b0b4dd72ccce, both equal to eval_protocol_rag.frozen.json joint"
        status: pass
    human_judgment: false
  - id: D3
    description: "The user-decision-1 exemption is in the frozen-tree history, appended by a freeze that changed no file hash (114 files, sha256 unchanged)"
    requirement: DOC-01
    verification:
      - kind: other
        ref: "yaml history: 2 entries, one quoting generation/safety/engine.py and RUFF_GATE_EXEMPTION_REASON, none containing 'preview'"
        status: pass
    human_judgment: false
  - id: D4
    description: "The invariants hold: the tests pinning 527fffca099d25b1 and feat_4f087f39734f8c14 pass, INFERENCE_PIPELINE_VERSION is unchanged since Phase 9, test_access_count is 1"
    requirement: DOC-01
    verification:
      - kind: unit
        ref: "test_contract_regression_pins.py, test_model_card.py, test_encoder_specs_dual.py, test_inference_results_v11.py (src/ai); test_screening_api.py, test_analysis_api.py (backend); test_train_mil_contracts.py, test_refit_register.py (experiments)"
        status: pass
    human_judgment: false
  - id: D5
    description: "The first freeze was reviewed and approved by the user before it was committed (blocking human checkpoint, Task 2)"
    requirement: DOC-01
    verification: []
    human_judgment: true
    rationale: "The release values and the 114-file tree are a human decision (D-03); the approval is recorded verbatim below"

duration: 15 min (this run; Task 1 ran in the previous executor)
completed: 2026-10-29
status: complete
---

# Phase 18 Plan 21: Release freeze Summary

**v1.0.0 release manifest frozen over 114 files (tree sha256 8cfad94a...bfec) with check exit 0, after adding a no-argument `rag_run.live_fingerprints()` whose live rcfg/gcfg equal the Phase 17 joint block.**

## Performance

- **Duration:** about 15 min for the finishing run (Task 1 was the previous executor's)
- **Started:** 2026-10-29T07:46+07:00 (finishing run)
- **Completed:** 2026-10-29T08:10+07:00
- **Tasks:** 3 (Task 1 tracer in the previous run, Task 2 user checkpoint, Task 3 here, plus the user-chosen check-2 fix)
- **Files modified:** 6 (2 created, 4 modified)

## Accomplishments

- Task 1 (previous executor): every release value assembled from real artefacts and equal to its source: V4 and V0 weights sha256 (registry == Phase 16 card == file), pipeline 1.1.0, LLM and bge-m3 digests, `idx_8cf237528cb333ff`, `kg_8a3ad06db42a11b8`, `rcfg_0efc0e79c8e05666` and `gcfg_ac16b0b4dd72ccce` from the joint block, cohort label and selection sha256 equal to the committed pins, vision `test_access_count` 1. The preview freeze (114 files, 47 patterns) lived outside the repository.
- Check 2 fix: the preview `check` exited 1 on one issue (`rcfg/gcfg: unavailable (owner 17-05/17-08): rag_run exposes no live_fingerprints()`), because 17-08 shipped only `compute_fingerprints(*, rcfg_identity, generation, suite_sha256=None)`. `live_fingerprints()` now exists and the preview `check` exits 0 with the tree sha unchanged (8cfad94a...bfec).
- Initial freeze committed (`release_v1.yaml`), with the user-decision-1 history entry appended by a freeze that changed no file hash; `check` exits 0 and `test_frozen_tree_matches_release` runs and passes.

## Task Commits

1. **Task 1: assemble release_v1.yaml and preview the freeze outside the repository** - no commit (by design; nothing in the repository changes)
2. **Task 2: user review of the release values and the preview** - no commit (checkpoint), reply recorded below
3. **Check-2 fix (user decision), RED** - `7796dcf` (test)
4. **Check-2 fix (user decision), GREEN** - `ce2668c` (feat)
5. **Task 3: initial freeze, history entry, invariants** - `9307bc4` (chore)

**Plan metadata:** the docs commit carrying this SUMMARY (STATE.md, ROADMAP.md and REQUIREMENTS.md are left to the orchestrator).

## User review (Task 2), recorded verbatim

The user replied **"approved"**. The approval covers the release values and the 114-file tree shown in the preview, on the condition that `check` exits 0 after the check-2 fix. The condition held: the preview `check` and the committed `check` both exit 0 with `issues: []`.

## Function design: `rag_run.live_fingerprints()`

Where each input comes from (all read live, none defaulted):

| Input | Source |
|---|---|
| index, vectors, corpus, KG, embedder identity | the active index manifest: `read_active_index(rt_paths.rag_indexes_dir())` then `read_index_manifest` |
| `qf_version`, `retriever_version` | `SUPPORTED_QF_VERSIONS[0]`, `RETRIEVER_VERSION` (code) |
| retriever config | `tuned_retriever_config(frozen.retrieval.tuned_params)` from the committed `experiments/configs/eval_protocol_rag.frozen.json`, `mode="hybrid"` (the way the preflight builds the live rcfg) |
| generation identity | `live_generation_identity(settings, ollama_version=...)` with `GenerationSettings.from_env()` (`allow_synthetic`/`allow_fake_llm` forced off, as the preflight does) |
| Ollama version | `live_ollama_version(settings)`: `make_provider(settings).verify_model().server_version` (one `GET /api/version` plus the tag listing; read-only) |

The result is `compute_fingerprints(rcfg_identity=..., generation=...)`, i.e. `{"rcfg", "gcfg"}`. `release.default_probes` reads `result.get("rcfg_id", result.get("rcfg"))` and the same for gcfg and returns `{"rcfg_id", "gcfg_id"}`, so the keys `rcfg`/`gcfg` are accepted (confirmed in the code and by `test_the_release_probe_reads_the_live_fingerprints`).

Reuse (no second derivation):

- `rag_run.rcfg_identity(manifest, config)` is the single place the `rcfg_payload` keyword set is built from a manifest. `eval_rag_cmds.retrieval._rcfg` and `eval_rag_cmds.freeze._rcfg_block` now call it (they previously each spelled the eight fields out).
- `rag_run.tuned_retriever_config(tuned_params)` is the single place tau/w_kg/k_vec are applied to `RetrieverConfig`; `eval_rag_cmds.retrieval._base_config` calls it.
- `live_generation_identity` and `compute_fingerprints` were reused unchanged.
- The Ollama version reuses the provider primitives (`make_provider`, `verify_model`) that the generation preflight uses. The preflight's own wrapper (`gen._make_provider`) carries an experiments `ctx`, a dry-run branch and the experiments error mapping, so it stays in experiments; the pure primitive is shared.

Failure behaviour: no active index raises `EvalError("index_unavailable")`; no freeze file raises `EvalError("protocol_not_frozen")`; a freeze file without a retrieval block raises `EvalError("protocol_not_frozen")`; an unreachable Ollama raises the provider's `LLMUnavailableError`. `release.default_probes()` wraps any such failure as `ProbeUnavailable(owner 17-05/17-08, "... could not be computed (<code>)")`, so the check reports `unavailable (owner 17-05/17-08)` with no path in the text and never a pass on a guess.

## Live rcfg/gcfg versus the joint block

| | live (this host, Ollama 0.32.4) | joint block of 48fcac9 | equal |
|---|---|---|---|
| rcfg | `rcfg_0efc0e79c8e05666` | `rcfg_0efc0e79c8e05666` | yes |
| gcfg | `gcfg_ac16b0b4dd72ccce` | `gcfg_ac16b0b4dd72ccce` | yes |

No semantic change to rcfg/gcfg: the refactor is behaviour-preserving (176 experiments rag tests and the 9 new tests agree).

## Check output

Preview (after the fix, before freezing in the repository), exit 0:

```json
{"command": "check", "frozen_tree_sha256": "8cfad94afd9c875569a164a24564191e426cb0cec4254aa513e72a823e87bfec", "issues": [], "ok": true}
```

Final (`experiments/configs/release_v1.yaml`), exit 0, identical output.

Before the fix the preview check exited 1 on exactly one issue (`rcfg/gcfg: unavailable (owner 17-05/17-08): rag_run exposes no live_fingerprints()`).

## Frozen tree and history

- Tree sha256 `8cfad94afd9c875569a164a24564191e426cb0cec4254aa513e72a823e87bfec`, 114 files over 47 patterns; identical in the preview, after the fix and after the history entry. It did not change because no frozen-pattern file changed: `rag_run.py`, `release.py` and `experiments/eval_rag_cmds/*` are not in `DEFAULT_FROZEN_PATTERNS` (checked against the pattern list).
- History entries (2):
  1. `2026-10-29T00:56:11Z` "initial v1.0.0 freeze after Phase 16 and the dev-only Phase 17 closure (18-21)"
  2. `2026-10-29T00:56:25Z` the D-17 lint-gate exemption of `src/ai/wsi_ai/generation/safety/engine.py` (F401, F841) via `--per-file-ignores`, hash-pinned via RULESET_SHA256 and `version_pins.json`, no byte edit, no U-7, followed by the quoted `RUFF_GATE_EXEMPTION_REASON` (user decision 1, 2026-10-21). No entry contains "preview".
- Frozen-pattern files edited since the joint freeze 48fcac9: none. 18-20's full-suite confirmation: junit tests=5517, failures=0, errors=0, skipped=15.
- `grep -c tcga_nsclc_dual_path_abmil_v4_v1 release_v1.yaml` is 0; `grep -c "test_access_count: 1"` is 1.
- `demo: {}` is the empty optional block `dump_release` writes; 18-27 fills it. No slide id, absolute path or barcode is in the YAML.

## Invariants

- Tests pinning `527fffca099d25b1` (`test_contract_regression_pins.py`, `test_model_card.py`, `test_encoder_specs_dual.py` in src/ai; `test_screening_api.py`, `test_analysis_api.py` in src/backend; `test_train_mil_contracts.py`, `test_refit_register.py` in experiments): pass.
- Tests pinning `feat_4f087f39734f8c14` (`test_contract_regression_pins.py`, `test_inference_results_v11.py`, `test_multi_encoder_extraction.py`, `test_worker.py`): pass, except the real-cache pin test (`test_contract_regression_pins.py:110`), which skips because the `feat_4f087f39734f8c14` cache is absent after the data restore (pre-existing, see Issues).
- `INFERENCE_PIPELINE_VERSION = "1.1.0"` (introduced in the Phase 3 commit `8b2dd35`, not changed since; the release check compares it live).
- Vision `test_access_count` is 1. Phase 17 `rag_gold_v1` and `safety_v1` lock counts are 0 (held-out campaigns 17-41..17-48 deferred 2026-10-28; no RAG lock file exists), recorded separately and never folded into the vision number (Pitfall 15).
- `test_generation_versions.py` and `test_release.py` pass; no test in `test_release.py` is skipped (`test_frozen_tree_matches_release` ran and passed; it was the one skip before `release_v1.yaml` existed).

## Test results

- New: `src/ai/tests/test_eval_rag_live_fingerprints.py`, 9 tests (RED: 8 failed or errored for the missing `rag_run.live_ollama_version`/`rcfg_identity`/`live_fingerprints`, 1 passed trivially because the probe already reported unavailable; GREEN: 9 pass).
- Experiments rag suites (`test_eval_rag_retrieval_cli`, `_generation_cli`, `_protocol_file`, `_report_cli`, `_safety_cli`) after the refactor: 176 passed.
- Full `src/ai` suite, detached, post-change gate: junit `tests=5526 failures=0 errors=0 skipped=14` (5512 passed). Versus the 5517 / 15 skipped baseline: +9 new tests and -1 skip (the `release_v1.yaml absent` skip now runs).

## Files Created/Modified

- `experiments/configs/release_v1.yaml` - the v1.0.0 release manifest with the frozen tree and two history entries
- `src/ai/wsi_ai/evaluation/rag_run.py` - `rcfg_identity`, `tuned_retriever_config`, `live_ollama_version`, `live_fingerprints`; docstring of `compute_fingerprints` updated
- `src/ai/wsi_ai/release.py` - the default fingerprint probe wraps a failing `live_fingerprints()` as `ProbeUnavailable`; stale comment about 17-08 updated
- `experiments/eval_rag_cmds/retrieval.py`, `experiments/eval_rag_cmds/freeze.py` - call the shared helpers (behaviour-preserving)
- `src/ai/tests/test_eval_rag_live_fingerprints.py` - the 9 tests

## Decisions Made

- `live_fingerprints()` reads the active index (not the freeze's pinned index id): the release check asks what the checkout would ship; check 3 separately compares the active index with the release's `index_id`.
- A missing freeze file raises instead of using code defaults (the preflight's dev-time fallback is wrong for a release check).
- The 17-08-SUMMARY "Downstream contract" is left as written; this SUMMARY records its resolution: 18-21 added `live_fingerprints()` (and `rcfg_identity`/`tuned_retriever_config`/`live_ollama_version`) rather than changing the release probe's contract.

## Deviations from Plan

### User-directed / auto-fixed

**1. [User decision - Task 2] Added `rag_run.live_fingerprints()` and the shared rcfg helpers**
- **Found during:** Task 1 preview check (exit 1, owner 17-05/17-08)
- **Issue:** the plan assumed Phase 17 shipped a no-argument `live_fingerprints()`; 17-08 shipped only `compute_fingerprints(...)`. A real freeze could not pass check 2.
- **Fix:** the user chose "Add live_fingerprints (Recommended)"; implemented test-first (RED `7796dcf`, GREEN `ce2668c`), reusing one rcfg derivation in the freeze and the preflight.
- **Files modified:** `src/ai/wsi_ai/evaluation/rag_run.py`, `src/ai/wsi_ai/release.py`, `experiments/eval_rag_cmds/retrieval.py`, `experiments/eval_rag_cmds/freeze.py`, new test file
- **Verification:** live rcfg/gcfg equal the joint block; preview and final `check` exit 0; 176 experiments rag tests and the full src/ai suite green.
- **Committed in:** `7796dcf`, `ce2668c`

**2. [Rule 2 - Missing critical] The release probe turns any `live_fingerprints()` failure into `unavailable (owner ...)`**
- **Found during:** GREEN implementation
- **Issue:** `default_probes().fingerprints()` called `live()` bare, so an `EvalError` or `LLMUnavailableError` would surface as "probe failed (EvalError)" rather than the `unavailable (owner ...)` the plan and the user require.
- **Fix:** wrap in `ProbeUnavailable(_FINGERPRINT_OWNER, "... could not be computed (<code>)")` (no path or message text leaked).
- **Verification:** `test_the_release_probe_reports_unavailable_when_an_input_is_missing` and `..._when_ollama_is_unreachable`.
- **Committed in:** `ce2668c`

**3. [Task 1 precondition, recorded from the previous run] clean-tree evaluated excluding the user's `.gitignore` edit**
- **Found during:** Task 1 precondition (`git status --porcelain` empty)
- **Issue:** the working tree then held the user's uncommitted `.gitignore` edit (`.vscode/`).
- **Fix:** the clean-tree check was evaluated excluding that file; the orchestrator committed it as `cfcfcd7` at the user's choice, and the plain `git status --porcelain` check was empty before the preview re-run and before the freeze here.

---

**Total deviations:** 3 (1 user decision, 1 Rule 2, 1 precondition note)
**Impact on plan:** the only file additions are the check-2 fix and its tests; no frozen file changed and the frozen tree sha is identical before and after.

## Issues Encountered

- `ablation_table5.yaml` was edited by c5cb694 (split sha256 values re-derived after the data loss). That is before the joint freeze 48fcac9 and affects no release value; "frozen-pattern files edited since 48fcac9" is empty.
- The real-cache pin test (`test_contract_regression_pins.py:110`) skips because the `feat_4f087f39734f8c14` feature cache is absent after the data restore. Pre-existing and host-specific (it needs `data/processed` populated); the pin is otherwise covered by the other tests listed above.
- Ruff remains non-gating in v1 (18-30): `release.py` carries its pre-existing findings; the new code adds none (the one new broad `except` has a `noqa: BLE001`).

## Known Stubs

None. (`demo: {}` in `release_v1.yaml` is the intentionally empty optional block that 18-27 fills.)

## Threat Flags

None. The only new external contact is the read-only `GET /api/version` and `/api/tags` of the configured loopback Ollama, which the generation preflight already makes.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- Every later Phase 18 edit of a frozen-pattern file now needs `freeze --reason` and a green `check`.
- 18-27 adds the `demo` block (a re-freeze with a reason if its files are frozen).

## Self-Check: PASSED

- `experiments/configs/release_v1.yaml` and `src/ai/tests/test_eval_rag_live_fingerprints.py` exist; commits `7796dcf`, `ce2668c`, `9307bc4` exist.
- `check` exits 0; test_release.py has no skips; src/ai junit 5526 tests, 0 failures, 0 errors.

---
*Phase: 18-hardening-packaging-final-documentation*
*Completed: 2026-10-29*
