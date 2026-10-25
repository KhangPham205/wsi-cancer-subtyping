---
phase: 17-rag-safety-systems-evaluation
plan: 08
subsystem: evaluation
tags: [run-dir, manifest, jsonl-resume, test-lock, joint-subject, protocol-gate, lease, yield, fingerprints, d-01, d-05, d-07, d-08, d-09, d-10, d-32, d-52, f-01, f-02, f-08, f-14, f-20]

requires:
  - phase: 05-evaluation-harness
    provides: "run_manifest.write_run_manifest (05-14), test_lock.TestLock and write_test_access_record (05-15), runtime.paths (05-04), runtime.gpu_session.gpu_session (05-10)"
  - phase: 12-retrieval
    provides: "RetrieverConfig (12-07), hashed whole by rcfg_payload"
  - phase: 13-generation
    provides: "generation.identity.components_for and versions (13-07), read by live_generation_identity"
  - phase: 14-assistant-service-integration
    provides: "runtime.lease_yield.PriorityYielder (14-01), used lazily as the default pass yielder"
  - phase: 17-rag-safety-systems-evaluation
    provides: "records.config_fingerprint and FINGERPRINT_PATTERN (17-05)"
provides:
  - "experiments/configs/eval_rag_v1.yaml (eval-rag-config/1.0, D-08 defaults, m1_sources null, index_id null) and EvalRagConfig (extra=forbid)"
  - "rag_config: load_rag_config with cfgsha8, resolve_paths (absolute, repo-contained, never CWD), RagProtocol / RagFrozen models, write_rag_frozen, EvalError and EXIT_BY_CODE"
  - "rag_run: RagEvalRun (run dir plus manifest with repo-relative resolved_paths), JsonlTable (fsync, resume by key)"
  - "rag_run: commit_state / require_committed / require_unchanged (D-09 protocol gate)"
  - "rag_run: rcfg_payload, gcfg_payload, scfg_payload, live_generation_identity, compute_fingerprints, check_drift (D-01, F-20)"
  - "rag_run: joint_subject and acquire_test_access (one joint subject per lock over the Phase 5 TestLock, F-01), assert_not_test_slide (D-05)"
  - "rag_run: eval_pass / PassContext / require_memory / load_priority_yielder / refuse_synthetic_env (D-32)"
affects: [17-09, 17-10, 17-11, 17-12, 17-13, 17-22, 17-33, 18-21]

actuals:
  tokens: 29200
  tasks: 3
  commits: 6

tech-stack:
  added: []
  patterns:
    - "One lock, one joint subject, built only from frozen.joint and cross-checked against its own payload fingerprints"
    - "Lease, then unload, then memory guard, then item loop with boundary yields; no lease-off switch"
    - "Absolute paths only on stdout and preflight.json; the manifest carries repo-relative or tmp:<field> labels"
    - "git run as an argument list (never a shell) with inherited GIT_* repository variables stripped"

key-files:
  created:
    - experiments/configs/eval_rag_v1.yaml
    - src/ai/wsi_ai/evaluation/rag_config.py
    - src/ai/wsi_ai/evaluation/rag_run.py
    - src/ai/tests/test_eval_rag_config.py
    - src/ai/tests/test_eval_rag_run.py
  modified: []

key-decisions:
  - "EvalError and EXIT_BY_CODE live in rag_config.py and are re-exported by rag_run (identical objects; avoids a circular import); EXIT_BY_CODE adds gpu_busy (5) and upstream_missing (4) to the D-11 table"
  - "RagProtocol enforces only the envelope (schema, protocol_version, status) and passes the D-09 blocks through (extra=allow); the file sha256 is the pre-registration identity"
  - "RagFrozen.joint stores gcfg_payload (and optional scfg_payload) so joint_subject can check joint rcfg == gcfg_payload['rcfg']; retrieval.rcfg_payload carries the index id"
  - "A second RagEvalRun.create in the same minute with the same cfg raises EvalError('internal'); resume with RagEvalRun.open"
  - "Temp-dir paths are labelled tmp:<field> in manifests"
  - "joint_subject also requires each recorded gcfg/scfg to be the fingerprint of its recorded payload (config_drift otherwise), so a hand-edited freeze file cannot open a lock"
  - "The access record is written to <run>/test/test_access/<lock_name>.json because Phase 5's write_test_access_record confines records to test/"
  - "eval_pass resolves Phase 14's PriorityYielder before taking the lease, so a real pass without it is upstream_missing without ever holding the GPU; a dry run goes without a yielder"
  - "WSI_ALLOW_SYNTHETIC_CORPUS counts as set for any non-empty value (including 0), per D-11 'set in its environment'"
  - "The recompute entry point is compute_fingerprints, not live_fingerprints, so Phase 18's no-argument probe reports unavailable instead of raising TypeError"

patterns-established:
  - "Fingerprint prefixes passed to records.config_fingerprint carry the trailing underscore ('rcfg_', 'gcfg_', 'scfg_')"
  - "Pass hooks: on_release unloads Ollama only for eval_judge; on_reacquire re-checks memory first, then runs the caller's /api/ps and digest checks"

requirements-completed: [EVR-01, EVR-02, EVR-03, EVR-06]

coverage:
  - id: D1
    description: "D-08 config eval_rag_v1.yaml validated by EvalRagConfig (extra=forbid, m1_sources null, index_id null) and repo-root path resolution refusing paths outside the repo"
    requirement: "EVR-01"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_rag_config.py#test_eval_rag_v1_yaml_validates_with_d08_defaults"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_rag_config.py#test_paths_resolve_against_repo_root_not_cwd"
        status: pass
    human_judgment: false
  - id: D2
    description: "Run directory <stamp>_<ragdev|rag>_<cfgsha8> with a Phase 5 manifest (repo-relative resolved_paths) and a line-atomic resumable JSONL table"
    requirement: "EVR-01"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_rag_run.py#test_manifest_resolved_paths_are_repo_relative"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_rag_run.py#test_jsonl_append_fsync_and_resume_skips_done_keys"
        status: pass
    human_judgment: false
  - id: D3
    description: "Protocol commit gate: untracked, staged_only, modified and committed are told apart; edits after the commit are protocol_changed"
    requirement: "EVR-06"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_rag_run.py#test_protocol_commit_state_untracked_staged_modified_committed"
        status: pass
    human_judgment: false
  - id: D4
    description: "rcfg/gcfg/scfg fingerprints from live identities and config_drift on any difference"
    requirement: "EVR-01"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_rag_run.py#test_fingerprint_drift_config_drift"
        status: pass
    human_judgment: false
  - id: D5
    description: "Joint-subject test access: one access per lock for the jointly frozen configuration, a new subject needs a reason of 10+ non-space characters, rcfg must equal the rcfg embedded in gcfg, test slides never reach M1"
    requirement: "EVR-02"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_rag_run.py#test_lock_wrapper_joint_subject_idempotent"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_rag_run.py#test_second_subject_requires_new_access_reason"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_rag_run.py#test_joint_requires_rcfg_equal_to_gcfg_embedded_rcfg"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_rag_run.py#test_assert_not_test_slide_refuses_test_split"
        status: pass
    human_judgment: false
  - id: D6
    description: "Pass wrapper: lease, Ollama unload, memory guard and item-boundary yield with gpu_busy, insufficient_memory and upstream_missing refusals, and the synthetic-switch refusal"
    requirement: "EVR-03"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_rag_run.py#test_eval_pass_holds_lease_and_yields_each_item"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_rag_run.py#test_memory_guard_raises_insufficient_memory"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_rag_run.py#test_gpu_busy_maps_to_exit_5"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_rag_run.py#test_upstream_missing_when_priority_yielder_absent"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_rag_run.py#test_refuse_synthetic_env_outside_dry_run"
        status: pass
    human_judgment: false
  - id: D7
    description: "Reading of D-10 as one joint subject per lock (RESEARCH assumption A7): the user confirms or overrides it at the blocking 17-13 Task 2 checkpoint"
    requirement: "EVR-02"
    verification: []
    human_judgment: true
    rationale: "F-01 departs from the D-10 wording (per-command fingerprint subject); only the user can confirm that 'each lock shows access 1' was meant as one joint access"

duration: "Tasks 2-3 and close-out about 20 min after the Task 1 checkpoint (the Task 1 time is not carried across the checkpoint)"
completed: 2026-10-25
status: complete
---

# Phase 17 Plan 08: Eval run plumbing Summary

**Config to absolute paths to a run directory with a manifest and resumable JSONL, plus the protocol commit gate, rcfg/gcfg/scfg fingerprints with drift refusal, one-joint-subject test access over the Phase 5 lock, the D-05 slide guard, and a lease, unload, memory-guard and item-boundary-yield pass wrapper**

## Performance

- **Duration:** Tasks 2-3 and close-out about 20 min after the Task 1 checkpoint; the Task 1 time is not carried across the checkpoint
- **Started (this continuation):** 2026-10-25T16:50Z
- **Completed:** 2026-10-25T17:10Z
- **Tasks:** 3 of 3 (Task 1 tracer approved at the checkpoint, "approved, no more stops")
- **Files modified:** 5 created, 0 modified (all inside this plan's `files_modified`)

## Accomplishments

- Task 1 (tracer, 92a16cd): D-08 YAML, `EvalRagConfig`, absolute path resolution that refuses paths outside the repo, run directory with a manifest, `JsonlTable`.
- Task 2: `commit_state` tells untracked, staged-only, modified and committed apart in a tmp git repo. Payload builders hash the whole `RetrieverConfig` (tau is `similarity_floor`, F-20). `check_drift` refuses on any difference. `acquire_test_access` takes one joint subject per lock from `frozen.joint`. `assert_not_test_slide` reads the label CSV.
- Task 3: `eval_pass` holds the Phase 5 lease, unloads Ollama, checks `MemAvailable`, and yields at every item boundary through Phase 14's `PriorityYielder`. `refuse_synthetic_env` refuses a real command when the synthetic switch is set.
- 46 tests pass across `test_eval_rag_config.py` (14), `test_eval_rag_run.py` (28) and `test_eval_import_guard.py` (4); `ruff check` is clean on the four Python files.

## Task Commits

1. **Task 1 (tracer): config, absolute paths, run dir, manifest, resumable JSONL** - `92a16cd` (feat)
2. **Task 2 RED: failing tests for the protocol gate, fingerprints, joint access, slide guard** - `44712c8` (test)
3. **Task 2 GREEN: protocol gate, fingerprints and drift, joint-subject access, slide guard** - `3d1349c` (feat)
4. **Task 3 RED: failing tests for the pass wrapper and synthetic refusal** - `648d0be` (test)
5. **Task 3 GREEN: pass wrapper (lease, unload, memory guard, yield) and synthetic refusal** - `3eb4bd4` (feat)
6. **Post-Task-3 fix: rename the recompute entry point to `compute_fingerprints`** - `40db984` (fix; see Deviation 4)

**Plan metadata:** this SUMMARY's own commit (docs).

## Files Created/Modified

- `experiments/configs/eval_rag_v1.yaml` - the D-08 evaluation config (tracked; `m1_sources` and `index_id` null).
- `src/ai/wsi_ai/evaluation/rag_config.py` - config, protocol and frozen models, loaders, `resolve_paths`, `EvalError`, `EXIT_BY_CODE`.
- `src/ai/wsi_ai/evaluation/rag_run.py` - run directory, JSONL, protocol gate, fingerprints, joint-subject access, slide guard, pass wrapper.
- `src/ai/tests/test_eval_rag_config.py` - config, path, protocol and frozen-model tests.
- `src/ai/tests/test_eval_rag_run.py` - run, JSONL, gate, fingerprint, lock, guard and pass tests.

## Decisions Made

See `key-decisions` in the frontmatter. The five Task 1 choices were approved by the user at the tracer checkpoint. The five added during Tasks 2-3 (fingerprint-vs-payload self-check, `test/test_access/` record location, yielder resolved before the lease, any non-empty synthetic value counts as set, `compute_fingerprints` name) are explained in the deviations below.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking] Phase 14's `PriorityYielder` exists; the plan said it did not**
- **Found during:** Task 3
- **Issue:** The plan was written before 14-01 shipped and says to resolve the module at execution. It lives at `wsi_ai.runtime.lease_yield.PriorityYielder(lease, jobs_db, policy, *, on_release, on_reacquire, ...)`.
- **Fix:** `_priority_yielder_class` imports it lazily; the absent path is exercised with `sys.modules['wsi_ai.runtime.lease_yield'] = None`. The default pass yielder is the real class over `<jobs_dir>/jobs.sqlite3`. It never creates the DB, so with no DB the boundary is a no-op.
- **Files modified:** `src/ai/wsi_ai/evaluation/rag_run.py`
- **Verification:** `test_default_yielder_is_the_priority_yielder_over_the_jobs_db`, `test_upstream_missing_when_priority_yielder_absent`
- **Committed in:** 3eb4bd4

**2. [Rule 3 - Blocking] Access record path is `<run>/test/test_access/<lock>.json`, not `<run>/test_access/<lock>.json`**
- **Found during:** Task 2
- **Issue:** `write_test_access_record(relpath=...)` (Phase 5, 16-07) accepts only `test/**.json`. The `relpath` keyword is present, so the plan's "else the run's atomic writer" fallback was not needed.
- **Fix:** `relpath=f"test/test_access/{lock_name}.json"`.
- **Files modified:** `src/ai/wsi_ai/evaluation/rag_run.py`
- **Verification:** `test_lock_wrapper_joint_subject_idempotent` reads the record and checks `assert_no_absolute_paths`
- **Committed in:** 3d1349c

**3. [Rule 1 - Bug] Two bugs in my own Task 2 tests**
- **Found during:** Task 2 GREEN
- **Issue:** The RED commit passed `"rcfg"` to `records.config_fingerprint`; its prefixes carry the trailing underscore (`"rcfg_"`). A second test created two runs in the same minute, which `RagEvalRun.create` refuses by design.
- **Fix:** Corrected the prefixes and reused one run.
- **Files modified:** `src/ai/tests/test_eval_rag_run.py`
- **Committed in:** 3d1349c

**4. [Rule 1 - Bug] The recompute entry point could not be named `live_fingerprints`**
- **Found during:** Task 3 consumer check
- **Issue:** `release.default_probes().fingerprints()` calls `rag_run.live_fingerprints()` with no arguments whenever that attribute exists. My keyword-only function of that name would have raised `TypeError` inside the Phase 18 probe instead of reporting "unavailable".
- **Fix:** Renamed to `compute_fingerprints` (behaviour unchanged). Confirmed that `default_probes().fingerprints()` now raises `ProbeUnavailable: unavailable (owner 17-05/17-08): rag_run exposes no live_fingerprints()`. `release.py` was not edited.
- **Files modified:** `src/ai/wsi_ai/evaluation/rag_run.py`, `src/ai/tests/test_eval_rag_run.py`
- **Committed in:** 40db984

**5. [Rule 2 - Missing Critical] Extra integrity and robustness guards**
- **Found during:** Task 2
- **Issue:** The plan checks only joint rcfg == `gcfg_payload['rcfg']`. A freeze file whose recorded `gcfg` or `scfg` is not the fingerprint of its payload would still open a lock.
- **Fix:** `joint_subject` also checks `config_fingerprint('gcfg_', gcfg_payload) == gcfg` and, when a `scfg_payload` is present, that it embeds the same gcfg and hashes to `scfg` (all `config_drift`). `_git` strips inherited `GIT_DIR`, `GIT_INDEX_FILE` and similar variables so a hook-run test cannot read the wrong repository; `--literal-pathspecs` stops a file name acting as pathspec magic. `acquire_test_access` takes an optional `locks_root`.
- **Files modified:** `src/ai/wsi_ai/evaluation/rag_run.py`
- **Verification:** `test_joint_requires_rcfg_equal_to_gcfg_embedded_rcfg` (forged gcfg and scfg cases)
- **Committed in:** 3d1349c

**6. [Scope addition, not a rule fix] `live_generation_identity`**
- **Issue:** The plan lists no builder for the live generation identity, but `gcfg_payload` needs the Phase 13 pins. The filter-module import guard forbids importing `wsi_ai.generation.safety` from an evaluation module, so the ruleset sha cannot be read directly.
- **Fix:** `live_generation_identity(settings=None, *, ollama_version, knowledge_dir=None)` lazily calls `wsi_ai.generation.identity.components_for` for insight and followup with constant retrieval components (rcfg already covers them) and returns the `gcfg_payload` keyword set. `options_hash` is a mapping `{insight, followup}`.
- **Verification:** `test_live_generation_identity_reads_the_shipped_pins`
- **Committed in:** 3d1349c

---

**Total deviations:** 5 auto-fixed (2 blocking, 2 bugs, 1 missing critical) plus 1 scope addition.
**Impact on plan:** No scope creep beyond one helper the plan implicitly needs. `test_lock.py`, `release.py` and `eval_protocol.yaml` are untouched.

## Issues Encountered

- During Task 2 the user's own `experiments/datasets/tcga_nsclc/download.py fetch` run (re-acquiring the lost data tree) rewrote the tracked `experiments/configs/tcga_nsclc_luad_lusc.yaml` and `experiments/datasets/tcga_nsclc/SHA256SUMS.v1`. Neither is part of this plan; neither was staged or edited here, and both later showed clean in `git status`. All tests use tmp CSVs and tmp lock dirs, so they were unaffected by the data re-acquisition. The real held-out lock was never touched.
- Task 3 stubs: no live Ollama was contacted (the isolation fixture points `WSI_OLLAMA_HOST` at the closed port 9, and `unload_ollama_models` returns quietly) and the real GPU lease was not taken (the lease file lives in the per-test tmp `WSI_JOBS_DIR`).

## Verification

- Plan `<verification>`: `pytest -q tests/test_eval_rag_config.py tests/test_eval_rag_run.py tests/test_eval_import_guard.py` gives 46 passed, 0 failed, 0 skipped (before the rename; the rename run of `test_eval_rag_run.py` plus `test_release.py` also passed).
- Task 2 acceptance: the six behaviour tests pass; `git diff --name-only -- src/ai/wsi_ai/evaluation/test_lock.py` prints nothing; `grep -c "shell=True" rag_run.py` prints 0.
- Task 3 acceptance: the five behaviour tests pass and the import guard passes with `rag_run.py` and `rag_config.py` present.
- Consumer: `cd src/ai && pytest -q tests/test_release.py` gives 80 passed, 1 skipped (`release_v1.yaml` absent; created by 18-21). `cd src/backend && .venv/bin/python -m pytest -q tests/test_demo_smoke.py` gives 81 passed. No Phase 18 file was edited.
- `ruff check` clean on `rag_run.py`, `rag_config.py` and both test files.

## Downstream contract

**Phase 18 (`release.py` lines 615-685, plan 18-21) assumed `rag_run.live_fingerprints()` with no arguments. 17-08 does NOT ship that name.** What shipped:

- `rag_run.compute_fingerprints(*, rcfg_identity: Mapping, generation: Mapping, suite_sha256: str | None = None) -> dict[str, str]` returns `{"rcfg": "rcfg_<16 hex>", "gcfg": "gcfg_<16 hex>"}` plus `"scfg": "scfg_<16 hex>"` when `suite_sha256` is given. The keys are `rcfg`/`gcfg`/`scfg`, which the Phase 18 probe already accepts as `rcfg`/`gcfg`.
- `rcfg_identity` is the keyword set of `rag_run.rcfg_payload`: `index_id, vectors_id, corpus_version, kg_version, embedder{model,digest}, qf_version, retriever_version, retriever_config`. `generation` is the keyword set of `gcfg_payload` without `rcfg`, produced by `rag_run.live_generation_identity(settings=None, *, ollama_version, knowledge_dir=None)`.
- It needs arguments because the live rcfg identity needs a retriever index identity and an Ollama version probe, which a no-argument call cannot supply hermetically. 18-21 can either add a thin no-argument `live_fingerprints()` wrapper that gathers those inputs, or change the probe to call `compute_fingerprints`.
- Verified today: `default_probes().fingerprints()` raises `ProbeUnavailable("unavailable (owner 17-05/17-08): rag_run exposes no live_fingerprints()")`, the documented "absent" behaviour, and no longer risks a `TypeError`.

## Known Stubs

None. `RagFrozen` and the pass wrapper are complete library code; the CLI that calls them is 17-09 onward.

## Threat Flags

None. The only new surface is `git` run as an argument list in the protocol file's own repository (T-17-08-05); it is covered by the plan's threat register and `test_rag_run_has_no_shell_invocations`.

## Next Phase Readiness

- Ready: the 17-09 and later eval commands can import `RagEvalRun`, `JsonlTable`, `require_committed`, `acquire_test_access`, `eval_pass` and `refuse_synthetic_env` from `wsi_ai.evaluation.rag_run`.
- Open for the user: the F-01 reading of D-10 (one joint access per lock, assumption A7) is confirmed or overridden at the blocking 17-13 Task 2 checkpoint.
- Open for 18-21: the live-fingerprint entry point (see Downstream contract).

## Self-Check: PASSED

- Created files exist: `eval_rag_v1.yaml`, `rag_config.py`, `rag_run.py`, `test_eval_rag_config.py`, `test_eval_rag_run.py` (all FOUND).
- Commits exist: 92a16cd, 44712c8, 3d1349c, 648d0be, 3eb4bd4, 40db984 (all FOUND; six commits match `17-08`).
- TDD gate: Tasks 2 and 3 each have a `test(17-08)` RED commit followed by a `feat(17-08)` GREEN commit.
- `git diff --name-only` on `test_lock.py`, `release.py` and `eval_protocol.yaml` prints nothing.

---
*Phase: 17-rag-safety-systems-evaluation*
*Completed: 2026-10-25*
