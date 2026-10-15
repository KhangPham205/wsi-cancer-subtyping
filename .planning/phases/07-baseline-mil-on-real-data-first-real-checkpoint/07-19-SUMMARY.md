---
phase: 07-baseline-mil-on-real-data-first-real-checkpoint
plan: 19
subsystem: testing
tags: [test-isolation, r-40, protocol-template, pre-registration-safety, argv-scrub, wave-0]

requires:
  - phase: 05-training-evaluation-contracts
    provides: eval_protocol.yaml template, protocol validator, run_manifest writer
provides:
  - WSI_PROCESSED_DIR and WSI_MODELS_DIR tmp isolation in all three pytest suites
  - src/ai/tests/fixtures/eval_protocol_template.yaml (byte copy of the Phase 5 template)
  - Phase 5 template tests decoupled from the live protocol file (freeze-in-place safe)
  - total, token-aware run_manifest._scrub_arg (redaction token "<path>")
affects: [07-02 protocol freeze, 07-20 ADR-36, every Phase 7 test that touches processed or models dirs]

actuals:
  tokens: 9500
  tasks: 3
  commits: 6

tech-stack:
  added: []
  patterns:
    - "Autouse _isolate_wsi_env fixture identical in three suites; a real-data pin opts out with monkeypatch.delenv"
    - "Pre-registration template kept as a test fixture so the live protocol can be frozen in place"

key-files:
  created:
    - src/ai/tests/fixtures/eval_protocol_template.yaml
  modified:
    - experiments/conftest.py
    - src/ai/tests/conftest.py
    - src/backend/tests/conftest.py
    - src/ai/tests/test_contract_regression_pins.py
    - src/ai/tests/test_eval_protocol_template.py
    - src/ai/tests/test_run_manifest.py
    - src/ai/wsi_ai/evaluation/run_manifest.py

key-decisions:
  - "Protocol freeze happens in place (RESEARCH open question 1): write_run_manifest always reads eval_protocol_path(), so a second protocol file would record the wrong sha in every manifest. Template content survives as a test fixture. Rated reversible; ADR-36 (07-20) records it."
  - "WR-01 scope: only _scrub_arg is fixed. The review's extra contains_absolute_path backstop belongs in runtime/paths.py, which Phase 7 must not edit (D-02, XR-03); it is deferred to the Phase 5 owner."
  - "_scrub_arg path tokens end at , : = or the end of the argument, not at whitespace: the repository itself lives under '02. project', so splitting on whitespace would leak half of a repo path."

patterns-established:
  - "Real-data pin pattern: autouse isolation points at an empty tmp dir; the single test that proves a real cache calls monkeypatch.delenv(WSI_PROCESSED_DIR) and stays read-only"
  - "Template assertions read TEMPLATE fixture; value-only assertions (R-10/R-11) read the live file and survive a freeze"

requirements-completed: [BAS-02]

coverage:
  - id: D1
    description: "All three autouse _isolate_wsi_env fixtures set WSI_PROCESSED_DIR and WSI_MODELS_DIR to absolute tmp paths; no suite can reach the real data/processed or data/models"
    requirement: BAS-02
    verification:
      - kind: unit
        ref: "cd src/ai && pytest tests/test_contract_regression_pins.py tests/test_runtime_paths.py (38 passed, no skip)"
        status: pass
      - kind: integration
        ref: "full src/ai (1312 passed, 1 skipped), src/backend (161 passed), experiments (329 passed)"
        status: pass
    human_judgment: false
  - id: D2
    description: "The CMU-1 real-cache pin still PASSES on this host (main checkout) by explicitly reading the repository's real processed dir"
    requirement: BAS-02
    verification:
      - kind: unit
        ref: "src/ai/tests/test_contract_regression_pins.py#test_cmu1_feature_id_real_cache"
        status: pass
    human_judgment: false
  - id: D3
    description: "Phase 5 template tests read the byte-copy fixture; manifests record the live protocol status; freezing eval_protocol.yaml in place keeps the tree green"
    requirement: BAS-02
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_protocol_template.py#test_fixture_is_byte_copy_while_template"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_protocol_template.py#test_manifest_records_frozen_status"
        status: pass
    human_judgment: false
  - id: D4
    description: "run_manifest._scrub_arg is total and leaks no absolute path, home path or user name for -o/abs, --k=a:/abs, comma lists, ~ and ~user, Windows drive/UNC and file:/// forms"
    requirement: BAS-02
    verification:
      - kind: unit
        ref: "src/ai/tests/test_run_manifest.py#test_scrub_arg_forms"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_run_manifest.py#test_manifest_with_hostile_argv"
        status: pass
    human_judgment: false

duration: 30min
completed: 2026-10-15
status: complete
---

# Phase 7 Plan 19: Test isolation, protocol template fixture and total argv scrub Summary

**Processed and models directories isolated in all three pytest suites (CMU-1 real pin still passes), the Phase 5 pre-registration template moved to a byte-copy fixture so the live protocol can be frozen in place, and a total token-aware `_scrub_arg` for run manifests.**

## Performance

- **Duration:** about 30 min
- **Started:** 2026-10-15T10:26:53Z
- **Completed:** 2026-10-15
- **Tasks:** 3 (1 tracer, 2 TDD)
- **Files modified:** 8 (1 created)
- **Checkout:** main working tree (not a worktree), so the CMU-1 real-cache pin ran against the real `data/processed` and PASSED.

## Suite counts before and after

| Suite | Before | After |
|-------|--------|-------|
| src/ai | 1308 passed, 1 skipped | 1312 passed, 1 skipped |
| src/backend | 161 passed | 161 passed |
| experiments | 329 passed | 329 passed |

The one src/ai skip is `tests/test_filelock.py:133` (reads /proc), identical before and after. The CMU-1 pin is not skipped. The +4 in src/ai are the four new tests below.

## Accomplishments

- `_isolate_wsi_env` in `experiments/conftest.py`, `src/ai/tests/conftest.py` and `src/backend/tests/conftest.py` now also sets `WSI_PROCESSED_DIR` and `WSI_MODELS_DIR` to `tmp_path/processed` and `tmp_path/models` (env lines textually identical in the three files); the docstring says Phase 7 (07-19) added them.
- `test_cmu1_feature_id_real_cache` opts out with `monkeypatch.delenv("WSI_PROCESSED_DIR", raising=False)` so it still proves the real CMU-1 cache. No other test needed adapting: `test_runtime_paths.py` and `test_paths_parity.py` already `delenv` these variables themselves, and no production code changed in Task 1.
- `src/ai/tests/fixtures/eval_protocol_template.yaml` is a byte copy of `experiments/configs/eval_protocol.yaml` (`cmp` exits 0 at the end of the plan). `TEMPLATE` constant in `test_eval_protocol_template.py`; `_template()`, the refuse test, the `require_frozen=False` status test and the sha test read it. `test_template_values_match_R10_R11_evaluation` reads the live file through a new `_live()` (values only, survives a freeze).
- New tests `test_fixture_is_byte_copy_while_template` (bytes equal while the live file is a template; once frozen, the live file loads with `require_frozen=True` and its `cv` block equals the fixture's) and `test_manifest_records_frozen_status` (a frozen tmp protocol with `eval_protocol_path` patched in both `run_manifest` and `protocol` yields `status == "frozen"`, `protocol_version == 1`, sha of the file bytes).
- `test_run_manifest.py` compares the manifest status with `load_protocol(eval_protocol_path(), require_frozen=False)["status"]` instead of the literal `"template"`.
- `run_manifest._scrub_arg` rewritten: path tokens are found at the start of an argument, after a short-option prefix (`-o/abs`), and after `=`, `:` or `,`; absolute POSIX, `~`, `~user`, Windows drive roots, UNC and `file:///` forms are reduced to a repo-relative label (or basename, as before), else `<path>`. A label equal to the operator's user name or home-directory name becomes `<path>`. It never raises (embedded NUL, unexpandable `~user`, bare `/` all return a string). `scheme://host` URLs are left alone. `_command_block` is unchanged; `runtime/paths.py` is untouched.

## Task Commits

1. **Task 1 (tracer): processed and models dirs isolated in all three suites** - `eacf23e` (test)
2. **Task 2 (TDD): template tests read a fixture copy** - RED `1687b47` (test), GREEN `35b7b59` (feat)
3. **Task 3 (TDD): total token-aware argv scrub** - RED `044c110` (test), GREEN `e1e3d23` (feat)

**Plan metadata:** recorded in the docs(07-19) commit that follows this summary.

## Files Created/Modified

- `experiments/conftest.py`, `src/ai/tests/conftest.py`, `src/backend/tests/conftest.py` - WSI_PROCESSED_DIR / WSI_MODELS_DIR tmp isolation
- `src/ai/tests/test_contract_regression_pins.py` - CMU-1 real-cache pin opts out of the isolation
- `src/ai/tests/fixtures/eval_protocol_template.yaml` - byte copy of the Phase 5 template
- `src/ai/tests/test_eval_protocol_template.py` - TEMPLATE fixture, `_live()`, two new tests
- `src/ai/tests/test_run_manifest.py` - live-status comparison, `test_scrub_arg_forms`, `test_manifest_with_hostile_argv`
- `src/ai/wsi_ai/evaluation/run_manifest.py` - token-aware `_scrub_arg` and helpers

## Adapted tests (readers of `eval_protocol_path()` assuming "template")

Grepped all three suites. Adapted: `test_eval_protocol_template.py` (all status and bytes assertions) and `test_run_manifest.py:53` (status literal). Left on the live file on purpose: `test_template_values_match_R10_R11_evaluation`, `test_training_runner.py::test_template_cv_block_equals_r41_configs` and `test_paper_defaults_yaml_encodes_R11_and_requires_lr` (value/sibling-file reads that survive a freeze), the sha-equality assertions in `test_run_manifest.py` (`test_required_fields_and_protocol_sha`, `test_update_and_load_roundtrip`) and `experiments/tests/test_train_mil_contracts.py:66` (compare a manifest sha with the live file's own sha), and `test_runtime_paths.py:126` (path only). No Phase 5 assertion was weakened; the template assertions moved to the fixture with the same content.

## Decisions Made

- Protocol freeze location: in place (see key-decisions); ADR-36 in 07-20 records it.
- Whitespace does not terminate a path token in `_scrub_arg` (deviation from the plan wording, see below).

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] Path tokens in `_scrub_arg` do not end at whitespace**
- **Found during:** Task 3 design (read of the existing `test_argv_absolute_paths_reduced` and the repo location)
- **Issue:** The plan says a token "runs to the next `,`, `:`, `=` or whitespace". This repository lives under `.../02. project/...`, so splitting at whitespace would reduce only `/media/.../02.` and leave ` project/wsi-cancer-subtyping/...` in the manifest, and would break the existing whole-path argv tests.
- **Fix:** Tokens end at `,`, `:`, `=` or the end of the argument. Over-redaction of an argument with an embedded space is preferred to leaking.
- **Files modified:** `src/ai/wsi_ai/evaluation/run_manifest.py`
- **Verification:** `test_argv_absolute_paths_reduced`, `test_argv_flag_equals_absolute_path_reduced` and the new tests pass.
- **Committed in:** `e1e3d23`

**2. [Rule 2 - Missing Critical] User-name leak guard and URL/Windows handling in `_scrub_arg`**
- **Found during:** Task 3
- **Issue:** `relative_to_repo` falls back to the basename, so `~` or `/home/carol` alone would emit the user name; Windows drive and UNC strings are a single relative name on POSIX and would pass through verbatim; `file:///home/x` hides an absolute path behind `://`.
- **Fix:** A label equal to the user or home-directory name becomes `<path>`; Windows tokens use `PureWindowsPath(...).name`; `file:///` is scrubbed while other `scheme://` URLs are left alone.
- **Files modified:** `src/ai/wsi_ai/evaluation/run_manifest.py`
- **Verification:** `test_scrub_arg_forms` covers each form.
- **Committed in:** `e1e3d23`

---

**Total deviations:** 2 auto-fixed (1 bug, 1 missing critical)
**Impact on plan:** Both stay inside the plan's goal (no absolute path, home path or user name in `run_manifest.json`); no scope creep.

## Deferred (not fixed here)

- The 05-REVIEW WR-01 suggestion to add a `contains_absolute_path` backstop helper (a write-time guard that also catches an absolute path embedded inside a larger string, e.g. `--roots=data:/home/x`) belongs in `src/ai/wsi_ai/runtime/paths.py`. Phase 7 must not edit that file (D-02 "Phase 7 adds nothing to paths.py", XR-03 exit check), so the extension is deferred to the Phase 5 owner. `assert_no_absolute_paths` still only flags strings that start with an absolute form, which is why the scrub itself must be total.

## Issues Encountered

None. Pytest's `addopts = "-ra -q"` plus an extra `-q` suppresses the final count line; counts above were taken from runs with `-o addopts="-ra"` and from the progress lines of the baseline runs.

## Known Stubs

None.

## Threat Flags

None. T-07-05, T-07-06 and T-07-07 from the plan's threat model are mitigated as planned (tmp env isolation; total argv scrub plus the existing write-time guard; template fixture plus live-status manifest). No new network, auth or file-access surface.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- 07-02 can freeze `experiments/configs/eval_protocol.yaml` in place: the template tests read the fixture, the manifest test compares with the loaded live status, and `test_fixture_is_byte_copy_while_template` already handles the frozen case (same `cv` block).
- Every later Phase 7 test can rely on `processed_dir()` and `models_dir()` resolving to empty tmp directories; a test that needs the real cache must `delenv` explicitly and stay read-only.

## Self-Check: PASSED

- Created file present: `src/ai/tests/fixtures/eval_protocol_template.yaml`.
- Commits `eacf23e`, `1687b47`, `35b7b59`, `044c110`, `e1e3d23` exist in `git log`.
- `cmp experiments/configs/eval_protocol.yaml src/ai/tests/fixtures/eval_protocol_template.yaml` exits 0; `git diff --name-only 84d8231 HEAD` does not list `src/ai/wsi_ai/runtime/paths.py`.
- All three suites green (counts above); acceptance greps for `WSI_PROCESSED_DIR` / `WSI_MODELS_DIR` in the three conftests, `eval_protocol_template.yaml` in `test_eval_protocol_template.py` and `require_frozen=False)["status"]` in `test_run_manifest.py` all match.

---
*Phase: 07-baseline-mil-on-real-data-first-real-checkpoint*
*Completed: 2026-10-15*
