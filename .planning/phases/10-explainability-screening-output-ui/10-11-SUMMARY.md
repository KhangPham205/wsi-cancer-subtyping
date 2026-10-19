---
phase: 10-explainability-screening-output-ui
plan: 11
subsystem: cli
tags: [cli, attention-checks, r-49, r-25, r-26, privacy, run-manifest]

requires:
  - phase: 10-explainability-screening-output-ui
    provides: "10-06 wsi_ai.evaluation.attention_checks numerics and wsi_ai.inference.attention_probes torch probes"
  - phase: 05-evaluation-protocol
    provides: "run_manifest writer (make_run_id, write_run_manifest), gpu_session, runtime.paths"
provides:
  - "experiments/attention_checks.py: development-split-only CLI (randomisation, deletion vs random, fold stability) writing an attention-checks/1 run directory"
  - "experiments/tests/test_attention_checks_cli.py with the importable build_synthetic_world(root) helper (models_dir, processed_dir, model_id, inference_ids, fold_checkpoints, slide_ids, patients) and write_label_csv"
affects: [10-03 exit evidence run (reuses build_synthetic_world), 16-02 held-out attention (library only, never this CLI)]

actuals:
  tokens: 11300
  tasks: 2
  commits: 4

tech-stack:
  added: []
  patterns:
    - "CLI with no unlock path: --split test is recognised explicitly and refused with exit 4 during argument validation"
    - "Fail-closed split mapping: label-CSV split must be train or val for every slide and its patient; blank, absent or test exits 4 before any bag is loaded"
    - "allow_abbrev=False so no abbreviation can alias a removed flag; main() converts argparse SystemExit into a return code"

key-files:
  created:
    - experiments/attention_checks.py
    - experiments/tests/test_attention_checks_cli.py
  modified: []

key-decisions:
  - "Run id kind is attention_checks (Phase 5 make_run_id accepts only [a-z][a-z0-9_]), not the attention-checks spelling of D-49; the run dir is <YYYYMMDD-HHMM>_attention_checks_<sha8>"
  - "A patient is also refused when ANY of its slides is split == test, not only the probed slide (fail-closed extra guard)"
  - "Stability uses only the --fold-checkpoint models (named fold_0, fold_1, ...), at least two required, so no model path or id lands in the file"
  - "The deletion target is the probed model's own argmax on the bag, in raw softmax probability; per_slide deletion rows carry only patient_key, inference_id and numbers"
  - "Phase 16 amendment (16-02): held-out attention runs ONLY through the 10-06 library under Phase 16's own frozen subject; this CLI is never run on the test split and never will be"

patterns-established:
  - "Spy-on-the-lock-class tests: the lock class is imported only in the test module; the CLI source has zero references (grep 0 hits, plus a subprocess sys.modules check)"

requirements-completed: [XAI-06]

coverage:
  - id: D1
    description: "A synthetic dev run of all three checks writes a SYNTHETIC-TESTED attention-checks/1 run directory (attention_checks.json last, run_manifest.json) keyed by patient_key and inference_id only, with the caveat text"
    requirement: XAI-06
    verification:
      - kind: unit
        ref: "experiments/tests/test_attention_checks_cli.py#test_cli_synthetic_run_writes_json_labelled_synthetic"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_attention_checks_cli.py#test_cli_output_passes_privacy_scan"
        status: pass
    human_judgment: false
  - id: D2
    description: "No held-out access: --split test exits 4 before any file is opened, removed unlock flags and abbreviations exit 2, a test, blank or absent split exits 4 with no run dir, the lock class is never touched and the eval-locks dir is unchanged"
    requirement: XAI-06
    verification:
      - kind: unit
        ref: "experiments/tests/test_attention_checks_cli.py#test_cli_refuses_test_split_without_grant"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_attention_checks_cli.py#test_cli_does_not_import_the_lock_module"
        status: pass
      - kind: command
        ref: "grep -rnE 'new[-_]test[-_]access|TestLock|test_lock|acquire_test' experiments/attention_checks.py src/ai/wsi_ai/evaluation/attention_checks.py src/ai/wsi_ai/inference/attention_probes.py | wc -l == 0"
        status: pass
    human_judgment: false
  - id: D3
    description: "Trained model needs --label-csv, synthetic needs --allow-synthetic, paths resolve from repo_root() not the CWD, --out-root outside the runs dir exits 2, --gpu-lease off needs cpu, gpu_busy exits 5, an identifier finding blocks every write, an existing run dir is never overwritten"
    requirement: XAI-06
    verification:
      - kind: unit
        ref: "experiments/tests/test_attention_checks_cli.py#test_cli_refuses_trained_without_labels"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_attention_checks_cli.py#test_cli_paths_resolve_from_repo_root_not_cwd"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_attention_checks_cli.py#test_cli_gpu_lease_off_requires_cpu"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_attention_checks_cli.py#test_cli_gpu_busy_exits_5_without_cpu_fallback"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_attention_checks_cli.py#test_cli_privacy_finding_blocks_every_write"
        status: pass
    human_judgment: false
  - id: D4
    description: "Whether the checks say anything meaningful about attention on real data is not asserted anywhere; this plan only ships synthetic-tested plumbing"
    requirement: XAI-06
    human_judgment: true
    rationale: "Real-data attention checks are not run in this plan; interpretation (attention is not explanation) is a reviewer judgment at 10-03 / Phase 16"

duration: 20min
completed: 2026-10-19
status: complete
---

# Phase 10 Plan 11: Attention Checks CLI Summary

**Development-split-only `experiments/attention_checks.py` running the 10-06 library (cascade randomisation, top-vs-random deletion, fold stability) into an `attention-checks/1` run directory, with no unlock path: `--split test` exits 4 before any file is opened and a test, blank or absent label-CSV split exits 4 before any bag is loaded**

## Performance

- **Duration:** 20 min (about 14 min of it is the full experiments suite)
- **Started:** 2026-10-19T11:12:00Z
- **Completed:** 2026-10-19T11:32:00Z
- **Tasks:** 2
- **Files modified:** 2 (both created)

## Accomplishments
- The CLI accepts exactly the D-48 flags (`--models-dir`, `--model-id`, `--processed-dir`, `--inference-id` repeatable, `--inference-list`, `--checks`, `--fold-checkpoint` repeatable, `--label-csv`, `--split`, `--device`, `--gpu-lease`, `--allow-synthetic`, `--out-root`) with `allow_abbrev=False`. Numerics come only from the library; the file holds no local statistics.
- Validation order: argparse, then `--split` (test: exit 4 `test_access_refused`; other than `dev`: exit 2), lease mode, checks, directories (relative values against `repo_root()`, `--out-root` through `assert_run_dir_allowed`), contract, provenance, label requirement, inference results (model mismatch exit 3), label-CSV split mapping (exit 4), then bags (exit 6 on any compatibility problem), then the model work inside `gpu_session` (`GpuBusyError` exit 5).
- Output: `<runs>/<YYYYMMDD-HHMM>_attention_checks_<sha8>/{run_manifest.json, attention_checks.json}`; the JSON is written last and atomically after `scan_public_payload` returns `[]`; an existing run directory is exit 3 and is never overwritten. The synthetic run is labelled SYNTHETIC-TESTED and carries the caveat "attention is not explanation (Jain & Wallace 2019); association, not localisation". The stdout summary carries absolute resolved paths; nothing on disk does.
- 14 CLI tests; full experiments suite 618 passed (599 documented before + 14 new + 5 from earlier Phase 10 plans).

## Task Commits

1. **Task 1 (tracer): synthetic dev run writes a SYNTHETIC-TESTED attention-checks/1 run directory** - `973735d` (feat)
2. **Task 2 RED: failing tests for held-out refusal, trained-without-labels, privacy scan** - `4c52ca2` (test; 3 of 14 failed as expected)
3. **Task 2 GREEN: held-out refusal, fail-closed dev split, lease validation, privacy scan** - `0abaed4` (feat)
4. **Task 2 test fix: lease-off test made independent of the stability guard** - `fd8fba2` (test)

**Plan metadata:** recorded by the docs(10-11) commit that follows this file.

## Tracer gate

The tracer gate ran in its autonomous form per the user decision of 2026-10-19: after committing Task 1, its `<verify>` command (`pytest tests/test_attention_checks_cli.py -q`) was re-run end to end and passed, logged as `⚡ Tracer verified end-to-end — expanding`, then Task 2 started. No `checkpoint:human-verify` was returned for the tracer.

## Recorded for the exit evidence and later plans

- **Synthetic run directory (role label only):** `<YYYYMMDD-HHMM>_attention_checks_<sha8>` under the experiments runs directory; the tracer test pins this shape with a regex.
- **D-49 run-id spelling:** CONTEXT D-49 writes `attention-checks`; the Phase 5 writer (`make_run_id`, kind pattern `^[a-z][a-z0-9_]{0,31}$`) requires `attention_checks`, so the kind and directory use underscores. The schema string stays `attention-checks/1`.
- **16-02 amendment:** held-out attention is produced only through the 10-06 library under Phase 16's own frozen evaluation subject. This CLI has no unlock branch, refuses `--split test` with exit 4, and must never be run on the test split; Phase 16 must not add a grant path here.
- **Flagged assumption confirmed in code (XAI-06 edge semantics):** fixed seed 1337 on CPU is deterministic; every invocation creates a new run directory (an existing one is an integrity error); `attention_checks.json` is written last and atomically, so an interrupted run leaves no result claim. Confirm or amend at verification.
- **Reusable helper:** `build_synthetic_world(root, *, provenance=...)` in the test module is importable outside pytest for the 10-03 exit evidence run.

## Files Created/Modified
- `experiments/attention_checks.py` - the CLI (`main(argv)`, exit-code constants, `ATTENTION_CHECKS_SCHEMA`, `DEV_SPLITS`)
- `experiments/tests/test_attention_checks_cli.py` - 14 tests plus `build_synthetic_world` and `write_label_csv` helpers

## Decisions Made
See `key-decisions` in the frontmatter. In short: `attention_checks` run-id kind; patient-level fail-closed test detection; fold-only stability with anonymous model names; deletion on the probed model's own predicted class.

## Deviations from Plan

### TDD ordering note (Task 2)

Task 2 is `tdd="true"`. The Task 1 CLI was written with only the happy path, directory resolution and the run-dir guard; the Task 2 guards (`--split test` refusal, label-CSV split mapping, trained-without-labels, lease validation, privacy scan) were added after the RED commit. Of the 14 tests, 3 failed at RED (`test_cli_refuses_test_split_without_grant`, `test_cli_refuses_trained_without_labels`, `test_cli_privacy_finding_blocks_every_write`); the others passed at RED because the behavior already existed (path resolution, out-root, abbreviations off, missing-model and run-exists handling). One of those passes was a false pass: `test_cli_gpu_lease_off_requires_cpu` returned exit 2 only because the default `--checks` includes stability and the test passed no fold checkpoints. A probe of the Task 1 file showed that, with `--checks deletion`, the unguarded CLI raises `GpuLeaseConfigError`. The test was strengthened (`--checks deletion` plus an assertion on the message) and committed as `test(10-11)`; it fails on the Task 1 file and passes at GREEN. All 14 pass at GREEN.

**Total deviations:** 0 auto-fixed (Rules 1-3); 1 process note above.

## Issues Encountered
None. Ruff reports an import-order (I001) finding on both new files; the existing experiments scripts (`analyze_cv.py`) have the same finding because `import attention_checks` / `import cv_common` must follow the `wsi_ai` imports, so it was left as the repo convention.

## User Setup Required
None. No `WSI_*` setting was added.

## Known Stubs
None.

## Threat Flags
None. The CLI adds no network surface; it reads operator-named directories and a label CSV (barcodes stay in memory) and writes only under the experiments runs directory (T-10-11-01..05 mitigated and tested).

## Next Phase Readiness
Ready for the next Phase 10 plan. The exit evidence run (10-03 logical sub-plan) can import `build_synthetic_world` from `experiments/tests/test_attention_checks_cli.py`.

## Self-Check: PASSED

- `experiments/attention_checks.py` and `experiments/tests/test_attention_checks_cli.py` exist.
- Commits `973735d`, `4c52ca2`, `0abaed4` exist in `git log`.
- Acceptance criteria re-run: `"attention-checks/1"` count 1, `gpu_session` count 2, `write_run_manifest` count 2, XR-15 grep 0 hits, all 14 CLI tests pass, full experiments suite 618 passed.
