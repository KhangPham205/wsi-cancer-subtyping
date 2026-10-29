---
phase: 18-hardening-packaging-final-documentation
reviewed: 2026-10-29T00:00:00Z
depth: standard
files_reviewed: 47
files_reviewed_list:
  - experiments/benchmarks/benchmark_inference_e2e.py
  - experiments/check_report_sources.py
  - experiments/eval_rag_cmds/freeze.py
  - experiments/eval_rag_cmds/retrieval.py
  - experiments/tests/test_benchmark_inference_e2e.py
  - experiments/tests/test_benchmark_json_hygiene.py
  - experiments/tests/test_check_report_sources.py
  - scripts/bootstrap.sh
  - scripts/run_demo.sh
  - src/ai/pyproject.toml
  - src/ai/tests/conftest.py
  - src/ai/tests/test_committed_json.py
  - src/ai/tests/test_eval_rag_live_fingerprints.py
  - src/ai/tests/test_maintenance.py
  - src/ai/tests/test_real_state_guard_sidecars.py
  - src/ai/tests/test_release.py
  - src/ai/tests/test_report_sources.py
  - src/ai/tests/test_version_identity_invariance.py
  - src/ai/wsi_ai/committed_json.py
  - src/ai/wsi_ai/evaluation/rag_run.py
  - src/ai/wsi_ai/evaluation/report_sources.py
  - src/ai/wsi_ai/__init__.py
  - src/ai/wsi_ai/maintenance.py
  - src/ai/wsi_ai/release.py
  - src/backend/app/api/routes/slides.py
  - src/backend/app/main.py
  - src/backend/app/schemas/slides.py
  - src/backend/app/services/assistant_service.py
  - src/backend/app/services/slide_registry.py
  - src/backend/pyproject.toml
  - src/backend/scripts/collect_test_counts.py
  - src/backend/scripts/demo_smoke.py
  - src/backend/scripts/doctor.py
  - src/backend/scripts/freeze_constraints.py
  - src/backend/scripts/perf_triage.py
  - src/backend/scripts/profile_api.py
  - src/backend/tests/test_api_slides.py
  - src/backend/tests/test_collect_test_counts.py
  - src/backend/tests/test_demo_smoke.py
  - src/backend/tests/test_docs_consistency.py
  - src/backend/tests/test_doctor.py
  - src/backend/tests/test_no_path_leaks.py
  - src/backend/tests/test_profile_api.py
  - src/backend/tests/test_registry.py
  - src/backend/tests/test_route_id_validation.py
  - src/backend/tests/test_setup_scripts.py
  - src/frontend/src/services/api.ts
findings:
  critical: 1
  warning: 8
  info: 6
  total: 15
status: issues_found
---

# Phase 18: Code Review Report

**Reviewed:** 2026-10-29
**Depth:** standard
**Files Reviewed:** 47
**Status:** issues_found

## Summary

Scope was the Phase 18 delta (diff base `a3f1ff9^`), not unrelated Phase 14/15/17 code that happens to share a file.
`assistant_service.py`, most of `retrieval.py`/`freeze.py` and most of `main.py` are Phase 14/15/17 code. The only
Phase 18 changes in them are the 18-21 `rcfg_identity` / `tuned_retriever_config` refactor (behaviour-preserving, checked
line by line against the removed code) and the 18-07 version wiring in `main.py`. `assistant_service.py` has no Phase 18
change at all; its one in-range edit is the Phase 17 `graphrag-rrf-1.0.1` mirror.

The new library code (`committed_json.py`, `release.py`, `maintenance.py`, `report_sources.py`) is generally careful:
atomic writes, argv-only subprocesses, path-leak-free messages and containment checks on the destructive paths. The
destructive path of `maintenance.prune-tmp --apply` holds up (symlink refusal, strict parent equality, re-check before
removal). I ran two targeted tests (`test_frozen_tree_matches_release`, `test_default_patterns_match_the_real_tracked_tree`);
both pass.

The main concern is the R-32 "demo can never show test doubles as real" guard in `run_demo.sh`. It is built on a doctor that
deliberately ignores `src/backend/.env`, which is the file the demo API actually reads. The remaining findings are
robustness gaps in the operator scripts. Nothing here is user-decided, so none of the excluded items (ruff_gate non-gating,
the two split-pin host failures, the engine.py exemption) are reported.

## Critical Issues

### CR-01: `run_demo.sh` R-32 gate cannot see test doubles set in `src/backend/.env`

**File:** `scripts/run_demo.sh:123` (and `src/backend/scripts/doctor.py:429-435, 971-988`)
**Issue:** The header promises that `doctor.py --scope runtime` "fails when a test double is enabled, so a demo can never
show fakes as real". The doctor builds `Settings(_env_file=None)` and reads `ctx.environ` (the shell environment) only.
The API that `run_demo.sh` then starts (`cd src/backend && uvicorn app.main:app`, line 178) uses
`SettingsConfigDict(env_file=".env")` (`app/core/config.py:31`), so it loads `src/backend/.env`. A `.env` containing
`WSI_ALLOW_SYNTHETIC_MODELS=true`, `WSI_LLM_PROVIDER=fake` plus `WSI_ALLOW_FAKE_LLM`, or `WSI_RETRIEVER=fixture` leaves
`env.test_doubles_off` at `ok` and `env.unknown_wsi_keys` at `ok`. The only signal is an `ok` result with a hint that the
file exists. The demo then starts with doubles active and nothing refuses. `demo_smoke.py` does check the live
`assistant-status/1` `test_mode`, but `run_demo.sh` itself never does, and the smoke is a separate manual step. I could not
read `.env` (rule), so this is derived from the code paths, not from a reproduction.
**Fix:** Make the launcher check what the server actually runs with. After `/api/health` is up, GET `/api/assistant/status`
and refuse (stop both groups, exit 1) when `test_mode` reports `fake_provider`, `fixture_retriever` or
`synthetic_models_allowed`, or when `index.reason_code` is a synthetic one (reuse `demo_smoke.active_doubles`). Alternatively
have the doctor construct `Settings()` with the dotenv inside a child process and report only the names of the switches that
resolve on (never values), keeping its "never opens .env" promise for its own process.

```bash
# run_demo.sh, after the health loop
"$VENV_PY" "$BACKEND/scripts/demo_smoke.py" guard --base-url "$API_URL" || die "a test double is active in the running API"
```

## Warnings

### WR-01: `bootstrap.sh --recreate` deletes the venv, then cannot recreate it when the interpreter lives inside that venv

**File:** `scripts/bootstrap.sh:79-84, 105-112, 202-205`
**Issue:** With the venv activated, `command -v python3.12` resolves to `<venv>/bin/python3.12`. `PYTHON` keeps that
path. Step 1 (`import venv, ensurepip`) passes, then `rm -rf -- "$VENV"` removes the interpreter, and
`"$PYTHON" -m venv "$VENV"` fails with "No such file". The user is left with no venv and a non-zero exit. "Activate, then
re-run bootstrap with `--recreate`" is a normal workflow, and the same applies to `--python .venv/bin/python`.
**Fix:** Resolve the interpreter to its real path before any side effect and refuse one that lives under `$VENV`:
```bash
PYTHON="$(readlink -f -- "$PYTHON")"
case "$PYTHON" in "$VENV"/*) die "the interpreter lives inside the venv to be recreated; pass --python <system python>";; esac
```
Run the case check after `VENV` is computed (the realpath of a venv symlink points at the base interpreter, so also compare the unresolved path).

### WR-02: `create_app()` hard-fails when `wsi-backend` metadata is absent, while `/api/health` tolerates it

**File:** `src/backend/app/main.py:159` (vs `src/backend/app/api/routes/slides.py:18-23`)
**Issue:** `importlib.metadata.version("wsi-backend")` raises `PackageNotFoundError` at app construction time. The health
route and `doctor.py` both treat "not installed" as a supported state (`"unknown"`; "a bare checkout works too", doctor
line 78). On a checkout run through `--app-dir`/`PYTHONPATH` without the editable install, `import app.main` followed by
`create_app()` crashes, so the "unknown" branch of `_app_version` can never be reached through the app. The OpenAPI version
and `/api/health` `app_version` also diverge on that path, which D-19 says must agree.
**Fix:** Share one helper and use it in both places:
```python
def app_version() -> str:
    try:
        return importlib.metadata.version("wsi-backend")
    except importlib.metadata.PackageNotFoundError:
        return "unknown"
```
(put it in `app/core/` and import it from `main.py` and `slides.py`).

### WR-03: `run_demo.sh` build-staleness rule is narrower than the doctor's, so the doctor's hint is false

**File:** `scripts/run_demo.sh:79-82` vs `src/backend/scripts/doctor.py:902-913`
**Issue:** `frontend_build_needed` compares `dist/index.html` only with files under `src/frontend/src`.
`check_frontend_build` also treats `package.json`, `vite.config.ts` and `index.html` as sources and warns "dist/ is older
than the sources; run_demo.sh rebuilds it". After editing `vite.config.ts` (for example the `/api` proxy target) or
`index.html`, the doctor says the demo will rebuild, but the launcher serves the stale `dist`.
**Fix:** Make the launcher check the same set:
```bash
frontend_build_needed() {
  [[ ! -f "$FRONTEND/dist/index.html" ]] && return 0
  for p in "$FRONTEND/package.json" "$FRONTEND/vite.config.ts" "$FRONTEND/index.html"; do
    [[ "$p" -nt "$FRONTEND/dist/index.html" ]] && return 0
  done
  [[ -n "$(find "$FRONTEND/src" -type f -newer "$FRONTEND/dist/index.html" -print -quit 2>/dev/null)" ]]
}
```

### WR-04: `doctor.py` exits 0 when required release-dependent checks are `skip`

**File:** `src/backend/scripts/doctor.py:499-506, 1153-1155`
**Issue:** `need_release` returns `skip` when `release_v1.yaml` is absent. `exit_code` only counts
`required` + `fail`, so `models.deployed`, `models.baseline`, `ollama.llm_digest` and every `full`-scope release check skip,
and `--scope runtime` can exit 0 (the demo gate) without ever verifying the deployed model, its weights hash or the LLM
digest chain. The file exists today, so this is latent. A deleted or mis-pathed release file silently weakens the gate
instead of tripping it.
**Fix:** Treat a `skip` of a `required` check in `runtime`/`full` scope as a failure, or at least make `exit_code` nonzero
when any required check was skipped for `release_absent`:
```python
failed = any(e["level"] == "required" and e["status"] in ("fail", "skip") for e in self.checks)
```
(adjust to exempt genuine "not declared" skips such as an undeclared extra).

### WR-05: `perf_triage` claims "within budget" when the completeness flag is missing

**File:** `src/backend/scripts/perf_triage.py:354-360, 438-447`
**Issue:** `complete` is `None` when `complete_pointer` does not resolve or is not a bool. Only `complete is False` counts
as `incomplete`. For B5 and B11, whose docstring says partial route coverage must never yield a within-budget claim, an
artefact that lacks `/summary/B5/complete` (older schema, hand edit) is accepted as complete and recorded `within_budget` /
`accept`. The risk is a silent over-claim.
**Fix:** Treat an unresolvable completeness flag as "unknown", not "complete":
```python
incomplete = [i.source.id for i in resolved.values()
              if i.source.complete_pointer is not None and i.complete is not True]
```

### WR-06: `benchmark_inference_e2e.stop_child` can leave worker processes running

**File:** `experiments/benchmarks/benchmark_inference_e2e.py:270-286`
**Issue:** The loop sends SIGTERM to the process group and then waits for the group *leader* only. As soon as uvicorn exits,
`proc.wait` returns and the loop `break`s, so SIGKILL is never sent to remaining group members. A predict worker that is
mid-model-load or holds the GPU lease and ignores TERM survives, while `_run_real` then removes the scratch directory it
is working in. The docstring claims it stops "everything it spawned", and a surviving worker holds the production
`gpu_lock_path()` the module warns about.
**Fix:** After the leader exits, check the group and SIGKILL whatever remains:
```python
def _group_alive(pgid):
    try: os.killpg(pgid, 0); return True
    except ProcessLookupError: return False
...
deadline = time.monotonic() + grace_s
while _group_alive(proc.pid) and time.monotonic() < deadline: time.sleep(0.1)
if _group_alive(proc.pid): os.killpg(proc.pid, signal.SIGKILL)
```

### WR-07: Several CLIs and helpers crash with a traceback on malformed input instead of their documented error exit

**File:** `src/ai/wsi_ai/release.py:293-297`; `src/ai/wsi_ai/evaluation/report_sources.py:277-278`;
`src/backend/scripts/demo_smoke.py:1042-1055`; `src/backend/scripts/doctor.py:1299-1300`
**Issue:** Each case below was reproduced with the venv interpreter.
- `compile_pattern("a/[z-a]")` raises `re.error`, which is not a `ReleaseError`. `parse_release` / `release check` /
  `release freeze` then escape `main()`'s `except (ReleaseError, PathConfigError)` with a traceback instead of the
  documented exit 2 JSON.
- `_number_matches(1e25, Decimal(1), 4, 1)` raises `decimal.InvalidOperation` from `quantize` (it is outside the `try`),
  so a very large artefact value crashes `check_sources`.
- `validate_base_url("http://[::1")` raises `ValueError` from `urlsplit`, so `demo_smoke prepare/run` exits with a
  traceback, not a "usage" exit 2.
- `doctor.main` does not guard `report.to_dict()`; `assert_no_absolute_paths` raising there exits 1, which collides with
  the "required check failed" code.
**Fix:** Wrap and map to the module's own error type:
```python
try: return re.compile("".join(parts))
except re.error: raise ReleaseError("a frozen-tree pattern is not a valid glob") from None
```
```python
try: matched = any(exact.quantize(quantum, rounding=m) == shown for m in (...))
except InvalidOperation: return False
```
```python
try: parts = urlsplit(value)
except ValueError: raise DemoError("base_url_invalid", "--base-url is not a valid URL") from None
```

### WR-08: `collect_test_counts.subprocess_runner` has no timeout and discards stderr

**File:** `src/backend/scripts/collect_test_counts.py:524-543`
**Issue:** The suites include Playwright and a live-Ollama pytest. A hung child (a held port, a stuck browser, an Ollama
that never answers) blocks the collector forever, and the record is the evidence for DOC-04. stderr is sent to
`DEVNULL`, so a suite that dies before writing its reporter file shows only "the reporter wrote no output" with no
diagnostics. Other Phase 18 scripts do pass timeouts to `subprocess.run`.
**Fix:** Add a per-suite `timeout_s` (default a generous bound, for example 3600 s) to `Suite`, pass it to
`subprocess.run`, and map `subprocess.TimeoutExpired` to `RunOutput(returncode=124, started=True)` so `_count_run` records
`errors=1` with a "timed out" note. Capture the last lines of stderr (normalised through `normalize_skip_reason`) into
the suite's `conditions`.

## Info

### IN-01: Assistant real-state guard ignores SQLite sidecars without the `#rows` fingerprint the jobs guard has

**File:** `src/ai/tests/conftest.py:367-373`, `src/ai/tests/test_real_state_guard_sidecars.py:1-48`
**Issue:** 18-30 makes `_assistant_state_snapshot` skip `-wal/-shm/-journal`, justified in the docstring by "the owning DB
file's size and mtime still show a real write". For a WAL-mode database a committed write lands in the `-wal` file and the
main file changes only at a checkpoint. A write through a connection that stays open (or an app that is still running) is
then invisible, while the jobs guard in the same file compensates with a read-only `#rows` fingerprint. The assistant
guard has no such fallback, so R-40 is weaker there.
**Fix:** Reuse the `_assistant_jobs_state_snapshot` row-fingerprint logic for `data/assistant/*.sqlite3`, or correct the
docstring and test so they do not claim the main file always shows a real write.

### IN-02: Honesty-level ranking is defined four times with two different defaults for unknown tokens

**File:** `src/ai/wsi_ai/evaluation/report_sources.py:102,256`; `src/backend/scripts/perf_triage.py:65,317`;
`experiments/benchmarks/systems_summary.py:72`; `src/backend/scripts/collect_test_counts.py:97-99`
**Issue:** `report_sources` ranks an unknown token as 99 (highest) and `perf_triage` as 0 (lowest). Both only ever receive
`HONESTY_LEVELS` tokens today. A future level would be handled in opposite directions by two consumers of the same
`honesty_tokens()` output.
**Fix:** Put one ordered tuple and a `lowest_honesty()` helper next to `honesty_tokens` in `wsi_ai/committed_json.py` and
import it everywhere.

### IN-03: RFC 6901 token decoding is copied three times, and `pointer_tokens` skips the `~` validation

**File:** `src/ai/wsi_ai/evaluation/report_sources.py:298-304, 478-479`; `src/ai/wsi_ai/committed_json.py:159-171`
**Issue:** `committed_json._pointer_tokens` rejects a bad `~` escape. `report_sources.pointer_tokens` and
`_nearest_label` decode without that check. The `report_sources` copy is meant to round-trip pointers the resolver has
already accepted, but `snapshot_document` calls `pointer_tokens(pointer)` on the raw note text first.
**Fix:** Export `pointer_tokens` from `committed_json` and call it from `report_sources`.

### IN-04: `PHASE18_SCHEMAS` is a registry no production code consults

**File:** `src/ai/wsi_ai/committed_json.py:44-56, 119-148`
**Issue:** `write_committed_json` enforces only "a string `schema` key", not membership in `PHASE18_SCHEMAS`; the set is
referenced only by tests. A typo such as `"api-latency/2"` is written and escapes the Phase 4 dispatch the module
docstring says the key exists for.
**Fix:** Either enforce `payload["schema"] in PHASE18_SCHEMAS` (with an explicit opt-out for non-Phase-18 callers) or
document that the set is a test fixture.

### IN-05: Smaller operator-tool gaps

**File:** `src/ai/wsi_ai/maintenance.py:501-504`; `scripts/run_demo.sh:205`; `experiments/benchmarks/benchmark_inference_e2e.py:441-446`;
`src/backend/tests/test_no_path_leaks.py:123-124`
**Issue:**
- `maintenance` with no `--data-root` skips the `is_dir` check that an explicit root gets. A missing default root yields
  `ok: true`, zero candidates and `unreadable: ["."]`, which looks like a clean data root.
- `run_demo.sh` prints `http://localhost:<port>` although the UI is bound to `127.0.0.1` only. A resolver that prefers
  `::1` first can show a confusing connection error.
- `spawn_load_seconds` treats `completed` as the first compute stage. When `mil_inference` is shorter than the 0.25 s poll
  interval, the whole wall time counts as spawn/load and B10 reads as 100 percent. The bias is conservative, but it is unlabelled.
- `test_get_responses_contain_no_filesystem_paths` asserts only `ok >= 1`. Only `slide_id` and `mask_id` are filled with real
  ids, so Phase 14/15 success bodies (screening, insight, report) are never scanned on the success pass. The docstring
  implies more coverage than the test gives.
**Fix:** Apply `is_dir` to the default root too; print `http://127.0.0.1:$UI_PORT`; record `spawn_load_s: null` when the
first observed stage is `completed`; assert a minimum 200-count on the success pass or add fixtures for the later routes.

### IN-06: Percentile label overstates what `profile_api` computes for small `--repeats`

**File:** `src/backend/scripts/profile_api.py:132-134, 53`
**Issue:** `sorted(values)[int(q * (n - 1))]` is recorded as `p95_ms`. With the default 30 repeats it is index 27 of 0..29,
about the 93rd percentile; with fewer than 20 repeats it is not the maximum either. It is disclosed in
`percentile_method` and shared with other Phase 10/17 benchmarks, so it is only a labelling concern against the B5 (p95 <= 20 ms)
and B11 budgets.
**Fix:** Keep the method for comparability, but state the effective percentile in `percentile_method`, or use the
nearest-rank method (`ceil(q * n) - 1`).

---

_Reviewed: 2026-10-29_
_Reviewer: Claude (gsd-code-reviewer)_
_Depth: standard_
