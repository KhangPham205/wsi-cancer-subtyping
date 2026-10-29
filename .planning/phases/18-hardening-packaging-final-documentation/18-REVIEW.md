---
phase: 18-hardening-packaging-final-documentation
reviewed: 2026-10-30T00:00:00Z
depth: standard
files_reviewed: 8
files_reviewed_list:
  - src/backend/scripts/demo_smoke.py
  - scripts/run_demo.sh
  - src/backend/tests/test_demo_smoke.py
  - src/backend/tests/test_setup_scripts.py
  - experiments/tests/split_rederivation_staging.py
  - experiments/tests/test_split_rederivation.py
  - experiments/tests/test_ablation.py
  - experiments/tests/test_evaluate_test.py
findings:
  critical: 0
  warning: 5
  info: 3
  total: 8
status: issues_found
---

# Phase 18: Code Review Report (re-review after 18-35 and 18-36)

**Reviewed:** 2026-10-30
**Depth:** standard
**Files Reviewed:** 8
**Status:** issues_found

## Summary

Scope: `git diff d6627a9..HEAD` over the eight files (18-35 split-pin tests through `cv_common.rederived_original_split_sha`;
18-36 `demo_smoke.py guard` and the live check in `run_demo.sh`). No blocker found. Answers to the four focus questions:

1. **Launcher fails closed on every non-zero guard exit and stops both process groups: yes.** `run_demo.sh:213` is
   `if ! "$VENV_PY" "$DEMO_SMOKE" guard ... >/dev/null; then die ...`; `if !` catches any non-zero status (1, 2, an import
   error, a missing script), `die` exits 1, the `EXIT` trap runs `cleanup` which calls `stop_group` for the UI and the API
   (TERM, then KILL). Only exit 1 is exercised end to end (see IN-02).
2. **Switch-value leak: none found.** `active_doubles` / `active_test_doubles` emit only `status.<path>` and `env.<NAME>`
   strings; `_Fail` reasons are `http_<code>` / fixed codes; stdout of a successful guard is discarded by the launcher and
   stderr carries names only. `test_guard_names_switches_only_never_values` covers case/whitespace variants.
3. **A differing split without a proof passing a pin test:** `test_real_heldout_plan_is_pinned` cannot pass (no record ->
   `None` != pin; broken record -> `CliError`; the proof is bound to the plan pin by the equality). The ablation pin test
   does not hash the real on-disk split at all and skips without a record (WR-03).
4. **End-to-end launcher tests leaving a process on 127.0.0.1:8000:** possible in the interrupted-run and killed-pytest
   cases (WR-01, WR-02). The normal and the failing-assertion paths are covered by the pid-file safety net.

## Warnings

### WR-01: Guard fails open when `test_mode` is absent or not a bool (docstring and launcher text claim fail-closed)

**File:** `src/backend/scripts/demo_smoke.py:476-491` (also `fetch_assistant_status` 494-498)
**Issue:** `_test_mode()` returns `{}` for a missing or non-mapping `test_mode`, and each flag is checked with `is True`. A
200 response with `schema_version == "assistant-status/1"` that lacks `test_mode`, or reports `"true"`/`1`, is accepted by
`guard` (and by `prepare`/`run`) as "no double". The guard's stated purpose is to refuse when the doubles "cannot be ruled
out" (`_guard_real_app` raises `status_unavailable` for exactly that reason), and the launcher prints "no test double
reported". The server schema defaults `test_mode` today, so this is latent, but any contract drift or a proxy answering on
8000 turns the guard into a pass-through.
**Fix:** Validate the slice in `fetch_assistant_status`:
```python
mode = payload.get("test_mode")
if not isinstance(mode, dict) or any(not isinstance(mode.get(f), bool) for f in TEST_MODE_FLAGS):
    raise _Fail("unexpected_payload")
```
and add a parametrised guard test (missing key, `null`, `"true"`) expecting exit 1 `status_unavailable`.

### WR-02: Launcher e2e test 1 has no safety net for non-timeout exceptions, so a stub can outlive the run on port 8000

**File:** `src/backend/tests/test_setup_scripts.py:705-712` (stub `_STUB_API` at 534-566)
**Issue:** The cleanup `try/finally` (`_kill_stub_processes`) starts only after `proc.communicate()` returns. Only
`TimeoutExpired` is handled. Any other exception during `communicate` (KeyboardInterrupt, a pytest-timeout plugin, a
harness kill) leaves the launcher, which is in its own session (`start_new_session=True`), running. If the guard ever
regressed to pass, that launcher sits in the ready loop for ever with the stub API bound to 127.0.0.1:8000 and the UI
`sleep 300`. The stub API also has no parent-death or idle timeout, so a SIGKILLed pytest leaves it bound until killed by
hand. In the timeout path the pid file may not exist yet when `_kill_stub_processes` runs, so a stub that bound the port
just before the kill is missed.
**Fix:** Wrap the whole launch in one `try/finally` that always runs `_kill_stub_processes(api_pid, ui_pid)` after
`os.killpg(proc.pid, SIGKILL)` when `proc.poll() is None`, and give the stub a watchdog, for example
`threading.Timer(120, lambda: os._exit(0)).start()` before `serve_forever()`.

### WR-03: Ablation pin test never ties the proven shas to the split files the pipeline loads

**File:** `experiments/tests/test_ablation.py:146-162`
**Issue:** `test_real_ablation_split_pins_are_proven_rederivations` proves that a record exists whose
`rederived_split_file` hashes to the pinned sha and whose restored provenance reproduces the original. It never hashes the
real `cv_split_v1.json` / `cv_split_patient_v1.json` (the files `run_ablation` reads via `cv.split_file`), nor checks that
the record names them. With a record present and a different on-disk split the test passes; without a record it skips, so
the proof the docstring promises ("each re-derived pin ... through the recomputed proof") is not tied to the data that is
actually used. (`run_ablation` re-checks the sha at run time, lines 857 and 907, so this is a test-coverage gap, not a
pipeline hole.)
**Fix:** After staging, assert for both records that `Path(record["rederived_split_file"]).name` equals
`Path(cfg["cv"]["split_file"]).name` (and the patient equivalent), and that
`hashlib.sha256((REPO/"data"/"splits"/task_id/name).read_bytes()).hexdigest()` equals the pin, like
`test_real_heldout_plan_is_pinned` does with `REAL_SPLIT`.

### WR-04: Staging-refusal test targets the real `data/` tree; a regression writes there and the test then fails for ever

**File:** `experiments/tests/test_split_rederivation.py:170-180`
**Issue:** The test sets `WSI_SPLITS_DIR` to `<repo>/data/splits_staging_refusal_probe`. If the guard in
`stage_real_split_rederivations` ever regressed, `destination.mkdir(parents=True)` and `copyfile` would create and fill a
directory in the real, git-ignored, irreplaceable data tree. The assertion `not inside.exists()` then flags it, but the
leftover directory stays and makes every later run fail until it is removed by hand. The project rule is that tests never
write under `data/`.
**Fix:** Redirect the guard's notion of the data tree to tmp instead of the real one:
`monkeypatch.setattr(split_rederivation_staging, "REPO_ROOT", tmp_path / "fake_repo")`, create `fake_repo/data`, and point
`WSI_SPLITS_DIR` inside it. Same assertions, no real path touched.

### WR-05: Launcher e2e tests skip silently when port 8000 is busy, so the CR-01 regression tests do not run on a developer machine

**File:** `src/backend/tests/test_setup_scripts.py:662-664`
**Issue:** `_require_free_api_port()` turns "something listens on 127.0.0.1:8000" into `pytest.skip`. A developer who runs
the real API (the normal state of this project) or a stale stub from WR-02 gets a green suite with the guard end-to-end
tests skipped. The check is also a time-of-check race for any second concurrent run.
**Fix:** Keep the skip out of the default path: fail with a clear message under a CI marker/env (for example
`if os.environ.get("CI"): pytest.fail(...)`), and name the skip in the final summary (`-rs` is already on). Optionally
make the launcher port overridable through an env var so the tests can bind an ephemeral port.

## Info

### IN-01: `_process_gone` is Linux-only and reports "gone" for a live process when `/proc` is missing

**File:** `src/backend/tests/test_setup_scripts.py:592-601`
**Issue:** After `os.kill(pid, 0)` succeeds, a missing `/proc/<pid>/stat` (macOS, a restricted container) returns `True`, so
`_assert_stub_processes_gone` passes vacuously. A `PermissionError` from `os.kill` (recycled pid of another user) is also
unhandled.
**Fix:** Return `False` when `/proc` is unavailable (or skip the test off Linux), and catch `PermissionError` as "alive".

### IN-02: Only guard exit 1 is exercised through the launcher; the `die` text overstates for non-refusal failures

**File:** `scripts/run_demo.sh:213-215`, `src/backend/tests/test_setup_scripts.py:690-722`
**Issue:** The parametrised launcher test covers two switch refusals and a 503. Exit 2 (guard usage or missing script) and
a guard crash (traceback) rely on `if !` alone and are untested. The `die` text says "the switch names are in the line
above", which is false for those cases (no JSON line, or a traceback).
**Fix:** Add one case whose venv stub makes the `guard` call exit 2 (for example the stub `python` exits 2 for `*/demo_smoke.py`
when `guard` is given) and assert exit 1, "both servers are stopped" and no "ready:". Reword to "(see the guard output above)".

### IN-03: The clean-status test stops the launcher with SIGINT, which is ignored when pytest runs as a background job

**File:** `src/backend/tests/test_setup_scripts.py:744-750`
**Issue:** A non-interactive bash started with SIGINT ignored cannot trap it (pytest in a backgrounded CI step or under
`nohup`). The launcher then waits out the 30 s `wait`, is SIGKILLed, and only the pid-file net stops the servers; the test
fails on `_assert_stub_processes_gone` instead of testing the Ctrl-C path.
**Fix:** Send `SIGTERM` (the launcher traps `TERM HUP` the same way and it is never inherited as ignored), or `signal.signal`
-reset SIGINT to default via `preexec_fn`/`restore_signals` in the `Popen`.

---

_Reviewed: 2026-10-30_
_Reviewer: Claude (gsd-code-reviewer)_
_Depth: standard_

## Carried over from the first Phase 18 review (8bab3a5, 47 files, 2026-10-29)

Added by the orchestrator so the open findings of the replaced report stay visible. Full text: `git show 8bab3a5:.planning/phases/18-hardening-packaging-final-documentation/18-REVIEW.md`.

- **CR-01** (`run_demo.sh` R-32 gate cannot see test doubles set in `src/backend/.env`): **closed by 18-36** (live `demo_smoke.py guard` after `/api/health`, fail closed; DEV_GUIDE and ADR-71 name the three switches the live status cannot show). The new WR-01 above is a hardening note on that guard.
- **Open, out of scope by the user's choice of 2026-10-29 (fix CR-01 only), advisory:**
  - WR-01 `bootstrap.sh --recreate` with the interpreter inside the venv
  - WR-02 `create_app()` hard-fails without `wsi-backend` metadata
  - WR-03 `run_demo.sh` build-staleness rule narrower than the doctor's
  - WR-04 `doctor.py` exits 0 when required release-dependent checks skip
  - WR-05 `perf_triage` "within budget" without the completeness flag
  - WR-06 `benchmark_inference_e2e.stop_child` can leave workers running
  - WR-07 traceback crashes on malformed input in several CLIs
  - WR-08 `collect_test_counts.subprocess_runner` has no timeout and discards stderr
  - IN-01 to IN-06 (sidecar fingerprint, honesty ranking duplicates, RFC 6901 decoding copies, unused `PHASE18_SCHEMAS`, operator-tool gaps, percentile label)
