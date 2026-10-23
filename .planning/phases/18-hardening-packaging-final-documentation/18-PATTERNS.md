# Phase 18: Hardening, packaging & final documentation - Pattern Map

**Mapped:** 2026-10-21
**Files analyzed:** 47 new or modified (grouped below)
**Analogs found:** 41 with an in-repo analog / 47 (6 have none or only a contract-only owner)
**Method:** read-only. Excerpts below were read this session. Paths are repo-relative, line numbers are from the checkout at mapping time (Phase 16 is executing in the same tree; treat uncommitted Phase 16 files as unstable).

## File Classification

| New/Modified File | Role | Data Flow | Closest Analog | Match |
|---|---|---|---|---|
| `src/ai/wsi_ai/release.py` | library + CLI (torch-free) | transform (hash) | `src/ai/wsi_ai/runtime/paths.py` (main/CLI) + `knowledge/errors.run_cli` | role-match |
| `src/ai/wsi_ai/maintenance.py` | library + CLI | file-I/O, batch | `knowledge/index_store.py::prune_indexes` + `_lock_file_is_free` | exact |
| `src/ai/wsi_ai/evaluation/report_sources.py` | library | transform (parse/check) | `wsi_ai/privacy.py` (scan/assert split) | role-match |
| `experiments/check_report_sources.py` | CLI | request-response | `experiments/datasets/tcga_nsclc/download.py` (`build_parser`, JSON exit table) | role-match |
| `experiments/benchmarks/benchmark_inference_e2e.py` | benchmark script | batch / subprocess | `experiments/benchmarks/heatmap_overhead.py`, `benchmark_feature_extraction.py` | role-match |
| `src/backend/scripts/reproduce_v1.py` | CLI orchestrator | batch, subprocess | `src/backend/scripts/perf_check.py` (Popen/env) + `experiments/prepare_features.py:1005-1028` (fixed-argv subprocess) + `knowledge/cli.py` (exit table) | partial (no existing STEPS-as-data orchestrator) |
| `src/backend/scripts/doctor.py` | CLI, checks table | request-response | `knowledge/errors.run_cli` JSON shape + `experiments/prepare_features.py::_gpu_idle_snapshot` | partial |
| `src/backend/scripts/perf_triage.py` | CLI aggregator | transform | `experiments/spikes/spikelib.py` (envelope, sanitize) | role-match |
| `src/backend/scripts/profile_api.py` | CLI, in-process TestClient | request-response | `src/backend/scripts/perf_check.py` (time_n, p95) + `test_seed_e2e_fixture.py` (TestClient) | role-match |
| `src/backend/scripts/freeze_constraints.py` | CLI | transform | `experiments/spikes/constraints-spikes.txt` header | partial |
| `src/backend/scripts/collect_test_counts.py` | CLI | batch, subprocess | `experiments/cv_common.py::git_tracked_and_clean` (subprocess) | partial |
| `src/backend/scripts/demo_smoke.py` | CLI, API client | request-response | `src/backend/scripts/seed_e2e_fixture.py` (main(argv), `--root`) + `perf_check.wait_for_health` | role-match |
| `scripts/bootstrap.sh`, `scripts/run_demo.sh` | shell | process lifecycle | none (no `.sh` tracked; no `scripts/` dir) | none |
| `requirements/constraints-linux-py312.txt` | config | n/a | `experiments/spikes/constraints-spikes.txt` | exact (header style) |
| `experiments/configs/release_v1.yaml` | config | n/a | `experiments/configs/*.yaml` (e.g. `tcga_nsclc_luad_lusc.yaml`) | role-match |
| `src/backend/app/api/routes/slides.py`, `schemas/slides.py` (health) | route/schema | request-response | same files (modify) | exact |
| `src/backend/app/services/slide_registry.py` (tree signature) | service | file-I/O, cache | same file (modify) | exact |
| `src/frontend/src/.../api.ts` (HealthResponse type) | type | n/a | same file (modify) | exact |
| `src/backend/tests/test_no_path_leaks.py` | test | request-response | `tests/test_tcga_redaction.py:60-125` | exact |
| `src/backend/tests/test_route_id_validation.py` | test | request-response | `tests/test_tcga_redaction.py` (`get_paths`, `fill`, `UNKNOWN_IDS`) | exact |
| `src/backend/tests/test_doctor.py` | test | subprocess/CLI | `tests/test_paths_parity.py` | role-match |
| `src/backend/tests/test_setup_scripts.py` | test | dry-run plan assertions | `experiments/tests/test_tcga_nsclc_download_cli.py` (dry-run + foreign CWD) + `test_seed_e2e_fixture.py` (load-by-path) | role-match |
| `src/backend/tests/test_docs_consistency.py` | test | parse docs | `src/ai/tests/test_datasets_docs.py` | exact |
| `src/backend/tests/test_collect_test_counts.py`, `test_demo_smoke.py` | test | CLI | `tests/test_seed_e2e_fixture.py` | exact |
| `src/ai/tests/test_release.py`, `test_maintenance.py`, `test_report_sources.py` | test | unit | `src/ai/tests/test_knowledge_index_activate_prune.py`, `test_datasets_torch_free.py` | exact |
| `experiments/tests/test_check_report_sources.py` | test | subprocess CLI | `experiments/tests/test_tcga_nsclc_download_cli.py` | exact |
| `experiments/tests/test_benchmark_json_hygiene.py` (modify) | guard test | scan | same file | exact |
| `src/backend/tests/test_registry.py` (extend) | test | file-I/O | same file | exact |
| `src/backend/tests/test_api_slides.py::test_health` (update) | test | request-response | same file | exact |
| `docs/ARCHITECTURE.md`, `DEV_GUIDE.md`, `DECISIONS.md`, `PLAN.md`, `TODO.md`, `README.md`, `AGENTS.md`, `experiments/README.md` | docs | n/a | existing sections (see below) | exact |
| `docs/v1-report.md` | doc (Vietnamese) | n/a | `docs/phase3-report.md` | exact |
| `docs/test-counts.json`, `experiments/benchmarks/{bottlenecks,api_latency,inference_e2e,phase18_perf,repro,demo_smoke}_v1.json`, `v1_report_sources.json` | committed JSON | n/a | `heatmap_overhead.json` + `MEASUREMENT_SCHEMAS` guard | exact |

## Cross-cutting discrepancies found while mapping (planner must read)

1. **`app.routes` does not enumerate routers on this FastAPI version.** CONTEXT D-14/D-15 and the RESEARCH "Route-inventory-driven fuzz" example iterate `app.routes` for `APIRoute`. The existing test `src/backend/tests/test_tcga_redaction.py:61-72` records that `include_router(..., prefix="/api")` is not flattened and a walk over `app.routes` "would scan almost nothing and still pass". Use `app.openapi()["paths"]` (as `get_paths`, line 74-75 below) as the enumeration source, or assert a minimum count the way `test_openapi_enumeration_not_blind` does. OpenAPI lists GET/DELETE and `{param}` names, which is all D-14/D-15 need; `test_route_inventory_is_complete` should compare against that set.
2. **Slide discovery already recurses.** `slide_registry.py:77` uses `os.walk(self.data_dir, followlinks=False)`; only the cache key (`:64-70, :92`) is top-level mtime. D-13 is a cache-key change, not a discovery rewrite.
3. **No `scripts/` dir and no tracked `.sh` file exist** (`git ls-files | grep '\.sh$'` is empty). `bootstrap.sh`/`run_demo.sh` have no shell analog; use the RESEARCH/CONTEXT D-21/D-23 spec and the Python script conventions below.
4. **No existing orchestrator with `STEPS` as data.** `reproduce_v1.py` is new shape; the nearest conventions are listed in its section.

---

## Pattern Assignments

### `src/backend/scripts/reproduce_v1.py` (CLI orchestrator, batch + subprocess) - XR-06 / R-46 and XR-13 / R-51

**Analogs (compose):**
- Process spawn, env copy, teardown in `finally`: `src/backend/scripts/perf_check.py:76-99, 153-158`.
- Fixed-argv subprocess with timeout, `check=False`, `OSError/SubprocessError` guard: `experiments/prepare_features.py:1005-1028` and `experiments/cv_common.py:670-695`.
- Parse the child's single JSON stdout object and match on `error.code`: `src/ai/wsi_ai/knowledge/errors.py:298-343` (`run_cli`; keys `ok, command, error{code,reason,message}, paths`).
- Argparse JSON-on-stderr usage errors, exit table, `--dry-run` that writes nothing: `experiments/datasets/tcga_nsclc/download.py:299-375` (`_Parser`, `main(argv) -> int`, `sys.exit(main())`).
- Exit constants to mirror: `knowledge/errors.py:47-51` (`EXIT_OK=0, EXIT_USAGE=2, EXIT_INTEGRITY=3, EXIT_UNAVAILABLE=4, EXIT_INTERNAL=5`); D-24 adds exit 1 for dirty tree and `gpu_busy_elsewhere`.

**Script bootstrap pattern** (`perf_check.py:26-29`): resolve repo from `__file__`, never CWD.
```python
BACKEND_DIR = Path(__file__).resolve().parent.parent
VENV_PY = BACKEND_DIR / ".venv" / "bin" / "python"
sys.path.insert(0, str(BACKEND_DIR / "scripts"))
```
(For the clone, derive `src/backend/.venv` from `<clone>`; do not use the real repo's venv path for R01 and later.)

**Spawn + guaranteed teardown** (`perf_check.py:84-90, 153-158`):
```python
proc = subprocess.Popen([...], cwd=str(BACKEND_DIR), env=env,
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    ...
finally:
    proc.terminate()
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()
```
Use this for R12 (uvicorn). Use `subprocess.run([...], capture_output=True, text=True, timeout=..., check=False)` with an argv list (no `shell=True`) for every other step.

**Dirty-tree / tracked-and-clean check** (`experiments/cv_common.py:672-695`): copy this git argv shape (`["git","status","--porcelain", ...]`, `cwd=repo_root`, 30 s timeout, `check=False`). Reuse by import only if allowed (cv_common is experiments-side; the backend script should copy the three lines, not import it).

**GPU-busy preflight** (D-24): `wsi_ai.runtime.gpu_lease.read_holder(lock_path)` (`gpu_lease.py:91-121`; returns None when no live holder; never probes the flock) plus Ollama `/api/ps`. The lock path is `wsi_ai.runtime.paths.gpu_lock_path(jobs_dir)` (`paths.py:154`).

**Absolute-only env** (`runtime/paths.py:83-101`): `_env_dir` raises `PathConfigError` on a relative `WSI_*` value; the env builder must only ever export `str(Path(...).resolve())` values. Valid variable names are `_DIR_ENV_VARS` (`paths.py:53-65`).

**`STEPS` as data + dry-run plan** (RESEARCH Pattern 2 and Code Examples; no in-repo analog): module-level tuple of step records, argv lists, placeholders `$REPO/$CLONE/$DATA_ROOT/$TMP/$RUNS` (the `<...>` spelling fails the committed-JSON guard, RESEARCH Pitfall 1). Copy the R05/R06 argv and `knowledge_env` verbatim from RESEARCH "Code Examples" (R06_BUILD, R06_VERIFY, R06_ACTIVATE, R06_OPEN). `STEPS` must be importable by path (see `test_docs_consistency.py` below).

**XR-06 rule:** R06 only calls the public readers after `index build`: `index verify --audits --reembed`, `index activate` (temp dir), `read_active_index`, `retrieval.cli open`. Never import or reference `verify_staged_index` (`knowledge/_index_checks.py:389`) or any `.tmp-idx_*` path.
**XR-13 rule:** R05 = exactly `sources validate` then `sources verify`; real raw only after `--raw-dir`; `WSI_KNOWLEDGE_DATA_DIR`/`WSI_INDEXES_DIR` point under `$TMP`; unset `WSI_RAG_INDEX_ID` and `WSI_ALLOW_SYNTHETIC_CORPUS`; no `sources check|fetch`.
**R09 env (RESEARCH F-4):** add `WSI_EVAL_LOCKS_DIR=$TMP/eval-locks`, real `WSI_SPLITS_DIR` and `WSI_EXPERIMENTS_RUNS_DIR` (read-only), because `experiments/register_model.py:244-263` refuses a model whose lock records any access.

---

### `src/backend/tests/test_setup_scripts.py` (test, asserts on a dry-run step plan)

**Analogs:** `src/backend/tests/test_seed_e2e_fixture.py:8-34` (load a script by path and call `main(argv)`), `experiments/tests/test_tcga_nsclc_download_cli.py:28-70, 266-296` (dry-run asserts nothing was sent or written; subprocess from a foreign CWD with a scrubbed env), `src/backend/tests/test_paths_parity.py` (grid of CWD x value kind, "never creates a lock file").

**Load-by-path pattern** (`test_seed_e2e_fixture.py:22-34`, copy exactly, rename):
```python
SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "reproduce_v1.py"

def _load_script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("reproduce_v1", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["reproduce_v1"] = module
    spec.loader.exec_module(module)
    return module
```

**Subprocess-from-foreign-CWD with scrubbed env** (`test_tcga_nsclc_download_cli.py:39-58`): strip inherited `WSI_*` keys, set `PYTHONPATH` to the `wsi_ai` source tree, run `[sys.executable, str(script), *argv]` with `cwd=tmp_path`, `capture_output=True, text=True, timeout=300`. Use for the CWD-independence test and `--dry-run` JSON capture.

**Dry-run assertions to write** (from RESEARCH "Dry-run test assertions"; named in VALIDATION):
- `test_reproduce_knowledge_steps_offline_readonly_temp_outputs` (XR-13): R05 argv is exactly `sources validate` then `sources verify`; no argv contains `check`, `fetch`; the real raw dir appears only after `--raw-dir`; no `WSI_KNOWLEDGE_DATA_DIR`/`WSI_INDEXES_DIR` value starts with `$DATA_ROOT`; every `WSI_*` directory value is absolute; `WSI_RAG_INDEX_ID` and `WSI_ALLOW_SYNTHETIC_CORPUS` absent from the R05/R06 env.
- `test_reproduce_verifies_index_only_via_public_opener` (XR-06): R06 argv sequence is build, verify, activate, open in that order; no argv or source text references `verify_staged_index` or `.tmp-`; post-condition checkers include "no `.tmp-idx_*` left".
- dirty-tree refusal and GPU-busy refusal: build a throwaway git repo in `tmp_path`, or monkeypatch the seam; assert exit 1 and `gpu_busy_elsewhere`. For the holder, write a sidecar via the `read_holder` schema (see `gpu_lease.py:91-121` for required keys) or monkeypatch `read_holder`.
- every `STEPS` id appears in the DEV_GUIDE section (shared with `test_docs_consistency`).

**Shell script tests** (bootstrap `--dry-run` quoting, 3.12 refusal, `run_demo.sh` loopback): there is no shell-test analog. Use `subprocess.run(["bash", str(script), "--dry-run", ...])` from `tmp_path` with the repo path (it contains `02. project`) and assert on stdout plan text and exit code; same helper shape as `_run` above.

---

### `src/ai/wsi_ai/maintenance.py` (library + CLI, file-I/O, batch)

**Analog:** `src/ai/wsi_ai/knowledge/index_store.py::prune_indexes` (`:590-690`) and `_lock_file_is_free` (`:554-585`).

**Non-blocking lock probe** (`index_store.py:554-585`): reuse the same body, do not hand-roll `os.path.exists`.
```python
def _lock_file_is_free(path: Path) -> bool:
    try:
        import fcntl
    except ImportError:  # pragma: no cover - non-POSIX fallback
        return False
    try:
        fd = os.open(path, os.O_RDWR)
    except OSError:
        return False
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return False
        ...
        return True
    finally:
        os.close(fd)
```
Alternative: `wsi_ai.runtime.filelock.FileLock.try_acquire()` (`filelock.py:42-100`). Phase 11 `index prune --clean-tmp` already reaps `.tmp-idx_*`; delegate or probe the same `.lock-idx_*` sibling.

**Tmp name patterns to match (D-16):** `feature_store.py:337-338` (`.tmp-{feature_id}-{uuid8}`, lock `.lock-{feature_id}`, `_FileLock` `:276-284`); `patch_manifest.py:103`; `models/checkpoint.py:497` (`.{name}.tmp-{uuid8}`). Note: CONTEXT cites older line numbers (`:330`, `:94`, `:243`); the numbers above are current.

**Test shape:** `src/ai/tests/test_knowledge_index_activate_prune.py:262-292` is the exact pattern for `test_maintenance.py`: create a stale tmp dir, `os.utime(..., (ancient, ancient))`, one free lock and one held lock via `FileLock(...).try_acquire()`, run with `apply=True`, assert the held one and young ones survive.

**CLI shape:** `knowledge/errors.run_cli` (one JSON object on stdout, typed exit codes). Torch-free proof: copy `src/ai/tests/test_datasets_torch_free.py:85-110` (fresh interpreter, assert `set(sys.modules)` adds only stdlib plus `wsi_ai`).

---

### `src/ai/wsi_ai/release.py` + `src/ai/tests/test_release.py` (library + CLI, transform)

**Analogs:**
- Digest over sorted `(display path, bytes)`: `src/ai/wsi_ai/generation/safety/ruleset.py:95-140` (`RULESET_FILES`, `_digest`, `read_bytes`). Copy its "sorted rows, path then NUL then bytes" structure; D-03's line format is `"<posix relpath>\0<sha256(bytes)>\n"` (RESEARCH "Frozen-tree hash" code is the ready implementation).
- CLI with `check`/`freeze` subcommands and `main(argv) -> int`: `src/ai/wsi_ai/runtime/paths.py:346` (`main`), `knowledge/cli.py:44-66, 503-516`.
- Atomic rewrite of one block: the `activate_index` tmp + `os.replace` pattern (`knowledge/index_store.py:439-541`; helper `wsi_ai.knowledge._fsio.atomic_write_bytes`).

**Anti-pattern (RESEARCH Pitfall 2):** the frozen patterns must cover `RULESET_FILES` (`ruleset.py:95-111`), `ROUTER_FILES` (`:114-120`), `experiments/configs/eval_protocol_rag.yaml` and `eval_protocol_rag.frozen.json` (RESEARCH ledger) besides the CONTEXT list. Never edit `generation/safety/*.py`, `privacy.py`, `text/normalize.py` to satisfy lint.

**Check 2 seam:** Phase 17's `records.config_fingerprint` / `rag_run.*_payload` do not exist yet. Inject them as callables (default raising a clear "owner phase 17" error) so `test_release.py` runs now with stubs; contract owner is 17-05/17-08 PLANs.

**Test patterns:** `test_datasets_docs.py:51-66` style repo-root constant (`REPO = Path(__file__).resolve().parents[3]`); a fixture tree in `tmp_path`; order independence and path sensitivity as in VALIDATION row 1; no absolute path or barcode in the yaml via `wsi_ai.privacy` (`assert_committed_json_clean`, `privacy.py:339`) applied to the loaded dict.

---

### `src/backend/app/api/routes/slides.py`, `schemas/slides.py` (health: add `app_version`, `data_dir_ok`)

**Analog:** same files.

Current route (`routes/slides.py:16-22`):
```python
@router.get("/health", response_model=HealthResponse)
def health(registry: SlideRegistry = Depends(get_registry)) -> HealthResponse:
    summaries = registry.list_summaries()
    return HealthResponse(openslide_version=openslide_version(), slides_count=len(summaries))
```
Current schema (`schemas/slides.py:25-28`): `status: str = "ok"; openslide_version: str | None = None; slides_count: int`. Add `app_version: str` and `data_dir_ok: bool`; never add a path. Version source: `importlib.metadata.version("wsi-backend")` (D-19); `FastAPI(version="0.3.0")` is at `app/main.py:98` (CONTEXT says `:84`, stale) and must read the same value. `data_dir_ok` can use `registry.data_dir.is_dir()`.

**Test update** (`tests/test_api_slides.py:10-17`): extend `test_health`, keep `assert "data_dir" not in body`; add `isinstance(body["app_version"], str)` and `isinstance(body["data_dir_ok"], bool)`. TS type: `src/frontend/src/.../api.ts` lines 29-35 (RESEARCH cites `:31-35`); no TSX consumer.

---

### `src/backend/app/services/slide_registry.py` (tree-signature cache key)

**Analog:** same file. Replace the key at `:63-70` and `:92`:
```python
dir_stat = self.data_dir.stat()
if self._cache is not None and self._cache[0] == dir_stat.st_mtime_ns:
    return self._cache[1]
...
self._cache = (dir_stat.st_mtime_ns, records)
```
with a signature from the RESEARCH "Tree-signature discovery" snippet (`os.scandir` stack, `follow_symlinks=False`, directory mtimes only, sorted). `self._cache` type becomes `tuple[int, list[SlideRecord]]` keyed by the signature. Keep the OSError branch (`:65-67`) and the `os.walk(..., followlinks=False)` loop (`:77`) untouched. Fallback if B11 breaks: 5 s TTL constant.

**Test extension** (`tests/test_registry.py`; fixtures `data_dir`, `wsi_path` from `tests/conftest.py:60-70`; style at `:59-64` and `:67-73`): create a nested `tcga_nsclc/slides/<id>/x.tif` after the first `discover()` and assert the second call sees it without a new `SlideRegistry`; assert cache reuse (same list object) when nothing changed.

---

### `src/backend/tests/test_no_path_leaks.py` and `test_route_id_validation.py` (integration, request-response)

**Analog:** `src/backend/tests/test_tcga_redaction.py:60-125` (exact). Reuse its enumeration and fill helpers:
```python
PARAM_PATTERN = re.compile(r"\{(\w+)\}")
UNKNOWN_IDS = {"slide_id": "slide_0000000000000000", "mask_id": "mask_0000000000000000",
               "extraction_id": "ext_0000000000000000", "feature_id": "feat_0000000000000000",
               "inference_id": "inf_0000000000000000", "job_id": "job_0000000000000000",
               "model_id": "unknown_model_0", "patch_id": "0", "patch_index": "0",
               "level": "0", "tile": "0_0"}

def get_paths(app) -> list[str]:
    return sorted(path for path, ops in app.openapi()["paths"].items() if "get" in ops)

def fill(template: str, **overrides: str) -> str:
    values = {**UNKNOWN_IDS, **overrides}
    return PARAM_PATTERN.sub(lambda m: values[m.group(1)], template)
```
`test_openapi_enumeration_not_blind` (`:78-87`) asserts `len(paths) >= 14` and that every placeholder name is fillable; copy that guard so a new parameter name fails loudly. For D-15 extend to `"delete" in ops` and iterate parameters per path. Scan with `wsi_ai.privacy.scan_public_payload` (signature `privacy.py:240-267`, API profile) and also the literal check for `str(tmp_path)` and the repo root. Fixtures: `app`, `client`, `data_dir`, `settings` (`tests/conftest.py:60-91`); isolation autouse `_isolate_wsi_env` (`conftest.py:94-`) already points Ollama at port 9 and every dir into tmp. Phase 14's isolated Settings builder (`settings_factory.make_test_settings`) is contract-only; use the existing `settings` fixture (VALIDATION Wave 0).

---

### `src/backend/tests/test_docs_consistency.py` (test, parse docs)

**Analog:** `src/ai/tests/test_datasets_docs.py` (exact style).
- Repo constants and doc paths (`:30-37`): `REPO = Path(__file__).resolve().parents[3]`, `README`, `DECISIONS`, etc.
- ADR heading regex (`:44-47`): `ADR_HEADING = re.compile(r"^## ADR-(\d+): ..." , re.MULTILINE)`; the contiguity test should use `^## ADR-(\d+): (.+)$` over `docs/DECISIONS.md` (headings exist for ADR-1..24 and ADR-26..48; ADR-25 arrives with Phase 14; RESEARCH F-6).
- Barcode/UUID scan: `wsi_ai.privacy.TCGA_BARCODE`, `GDC_UUID` (`privacy.py:53, 59`); reuse, never define a private regex. Known false positive: `docs/DECISIONS.md:1143` contains `file:///` in a pattern table; allowlist it by line with a reason.
- Acknowledgement constants are imported, not retyped (`:25-30`).
- Load `reproduce_v1.STEPS` with the load-by-path helper above (`sys.modules` registration included).

**Parse anchors to create in the docs themselves (RESEARCH F-10):**
- ARCHITECTURE API table (`docs/ARCHITECTURE.md:580-601` today groups routes: `/slides/{id}/tissue-mask[/{mask_id}[/overlay]]`, "POST/GET"): rewrite to one row per route with the exact FastAPI path (`{slide_id}` etc.). The test enumerates `app.openapi()["paths"]` (see discrepancy 1), normalising `{param}` names.
- DEV_GUIDE config table (`docs/DEV_GUIDE.md:117-130`, rows `| \`WSI_DATA_DIR\` | default | description |`): one row per `Settings.model_fields` key with prefix `WSI_`. Source of truth `src/backend/app/core/config.py` (env prefix at `:24-27`).
- Marked test counts: HTML comment key per suite (planner chooses the marker; test reads it).

---

### `experiments/tests/test_benchmark_json_hygiene.py` (modify: register schemas FIRST)

**Analog:** same file. Add the new names to `MEASUREMENT_SCHEMAS` (`:54-63`) following the Phase 10 precedent:
```python
MEASUREMENT_SCHEMAS = {
    "bench-tcga-prepare/1.0", "phase8_multi_encoder_benchmark/1.0", "phase8-benchmark-ids/1.0",
    # Phase 10 (10-26, D-53, D-54): registered before 10-30 writes the two JSON files.
    "heatmap-overhead/1.0", "heatmap-overhead/1.1", "heatmap-frame-time/1.0",
}
```
Add `bottlenecks/1`, `api-latency/1`, `repro-run/1`, `demo-smoke/1`, `report-sources/1` plus names for `phase18_perf_v1.json` and `inference_e2e_v1.json`. Companion test: copy `test_phase10_heatmap_schemas_are_registered_and_scanned` (`:181-191`) for each new schema: one clean sample passes, one with `inf_0123456789abcdef` fails and the message does not contain the text. Add a test routing `docs/test-counts.json` through `assert_committed_json_clean` (outside the Phase 4 glob, which is `BENCHMARKS.glob("*.json")`, `:27-28`). Note `experiments/tests/conftest.py` is modified by Phase 16 right now; do not copy from it.

**Writer-side rule (RESEARCH Pattern 4):** every script that writes a committed JSON calls `wsi_ai.privacy.assert_committed_json_clean(payload)` before writing. Placeholders `$REPO`, `$CLONE`, `$DATA_ROOT`, `$TMP`, `$RUNS`; no URLs, no `/usr/bin/...`, no `../`, no `slide_`/`pat_` IDs (use role labels).

---

### `src/backend/scripts/perf_triage.py` (CLI aggregator, transform)

**Analog:** `experiments/spikes/spikelib.py` (`sanitize`, `validate_envelope`, `SPIKE_RESULT_SCHEMA`) and the committed JSONs it will read (`experiments/benchmarks/heatmap_overhead.json`, `heatmap_frame_time.json`, `weasyprint_vi.json`, `gpu_lease_live.json`). Source shapes vary (RESEARCH ledger): per-source honesty extractor, not root `honesty_level`; normalise honesty strings to their leading enum token. RFC 6901 resolver is the one allowed hand-roll (~15 lines, `~0`/`~1`). `experiments/benchmarks/*.json` file names must not end in `.perf.json` (`.gitignore:255`). Exit codes 0 or 2 per D-06; use `argparse` + `main(argv) -> int` as in `download.py:369-375`.

---

### `src/backend/scripts/profile_api.py` (CLI, in-process TestClient)

**Analog:** `src/backend/scripts/perf_check.py` for measurement helpers:
```python
def p95(values):  # :32-36
    s = sorted(values); return s[min(len(s) - 1, int(len(s) * 0.95))]
def time_n(fn, n):  # :61-67
    ...perf_counter around fn()...
```
and `tests/test_seed_e2e_fixture.py:37-66` for building an app on explicit isolated `Settings` and a `TestClient(create_app(settings))` context. Pass temp `jobs_dir`, assistant dir, audit DB; `ai_worker_enabled=False`. RESEARCH Pitfall 8: `create_app` lifespan creates `data_dir` and `processed_dir` (`main.py:42, 58`); snapshot listing and mtimes before/after real dirs and fail on change. `perf_check.py:161` writes into `perf_results/`; do not copy that (Phase 18 writes `experiments/benchmarks/api_latency_v1.json` and raw `.pstats` under `experiments/runs/<ts>_profile_api/`).

---

### `src/backend/scripts/doctor.py` (CLI, checks)

**Analogs:** JSON object shape and exit-code discipline from `knowledge/errors.run_cli` (`:298-343`); `nvidia-smi` probe with fixed argv and 10 s timeout from `experiments/prepare_features.py:1011-1025` (`_gpu_idle_snapshot`, returns nulls on any failure, never creates a CUDA context); path-consistency check mirrors `src/backend/tests/test_paths_parity.py` (compares backend `Settings` resolved from `src/backend` with `wsi_ai.runtime.paths` helpers, including `gpu_lock_path()`). Index checks use `wsi_ai.knowledge.index_files.read_active_index` and `read_index_manifest` (`index_files.py:151-237`, no hashing). Ollama probes: `/api/version`, `/api/tags`, `/api/ps` only. Never read or echo `.env*`; only report existence (`config.py:24`). `env.unknown_wsi_keys` compares `os.environ` `WSI_*` against `Settings.model_fields` because `extra="ignore"` (`config.py:26`) drops typos.

**Test analog:** `tests/test_paths_parity.py` (grid, never touches real state). Torch-free proof: `test_datasets_torch_free.py:85-110` run against the script's import set.

---

### `src/backend/scripts/demo_smoke.py` and `test_demo_smoke.py`

**Analog:** `src/backend/scripts/seed_e2e_fixture.py` (`main(argv)`, exclusive CLI forms exit 2) with test shape `test_seed_e2e_fixture.py:54-78` (tracer test; `pytest.raises(SystemExit)` for argparse exit 2). `wait_for_health` from `perf_check.py:49-58` for the API wait. Slides referenced by `slide_id` only; role labels in committed JSON. `select` on fixture predictions: deterministic, fixture file per VALIDATION Wave 0.

---

### `requirements/constraints-linux-py312.txt` and `src/backend/scripts/freeze_constraints.py`

**Analog:** `experiments/spikes/constraints-spikes.txt:1-9` header (guarded by `experiments/tests/test_spike_constraints.py`). Copy the comment style: purpose line, `pip install -c` usage, note that `torch==2.14.0` matches `2.14.0+cu130` under PEP 440, then `name==version` lines. Use `pip freeze --exclude-editable`, drop pip/setuptools/wheel; two-pass flow for `[rag-build]` (RESEARCH F-7). Add a test analogous to `test_spike_constraints.py` (read it before writing; not opened here).

---

### `scripts/bootstrap.sh`, `scripts/run_demo.sh` (shell)

No analog. Use D-21/D-23 and RESEARCH Pitfall 14. Structural reminders from this repo: path contains `02. project` (quote everything, `"${BASH_SOURCE[0]}"`); files are mode 100644 so invoke with `bash scripts/...`; `trap` kills process groups; ports 8000/4173 fixed by `vite.config.ts` proxy and Playwright (`global.setup.ts`). Reuse the Python launcher shape from `perf_check.py:84-90` (`python -m uvicorn app.main:app --port ...`) for the uvicorn command, adding `--host 127.0.0.1` and no `--reload`.

---

### `experiments/benchmarks/benchmark_inference_e2e.py` (benchmark script)

**Analogs:** `experiments/benchmarks/heatmap_overhead.py`, `benchmark_feature_extraction.py`, `gpu_lease_live_check.py` (each uses `subprocess`; read before writing, not opened in this pass). Lease order for any CUDA init outside a worker job: `wsi_ai.runtime.gpu_session` (lease, Ollama unload, headroom, CUDA init; R-26). `resource_sampler.py` (Phase 17, 17-35) is contract-only: fall back to `/proc/<pid>/status` VmRSS (`perf_check.py:39-46`, `read_rss_mb`) and `nvidia-smi`, and record `not_measured` when absent.

---

### `experiments/check_report_sources.py` and `src/ai/wsi_ai/evaluation/report_sources.py`

**Analogs:** CLI shell from `experiments/datasets/tcga_nsclc/download.py:299-375` (JSON-on-stderr parser, subcommand `check`, `main(argv) -> int`); library split of `scan_*` / `assert_*_clean` from `privacy.py:240-282` (return findings, then raise); committed-snapshot refs only as exactly `{artifact, sha256}` via `privacy.artifact_ref` (`privacy.py:291-304`; RESEARCH F-9), pointer in a separate field because `experiments/runs/...` is `PATH_LIKE` (`privacy.py:115`). Fixture-report tests: `experiments/tests/test_tcga_nsclc_download_cli.py` subprocess pattern; library tests in `src/ai/tests` with torch-free proof.

---

### `docs/v1-report.md` and the doc rewrites

- **Report style:** `docs/phase3-report.md:1-12`. Header line: `> Ngày: <date> · Ngôn ngữ báo cáo: Tiếng Việt · Code/API/tài liệu kỹ thuật: Tiếng Anh`, then `> Mọi số liệu ... đã thực sự chạy trên máy này`, then `## Tóm tắt trạng thái` with a level/status table (rows `IMPLEMENTED`, `TESTED WITH SYNTHETIC FIXTURES`, `VERIFIED ON REAL SVS`). Phase 18 uses the five-level legend and the 22 headings of D-40.
- **ADR format** (`docs/DECISIONS.md:2209-2275`, ADR-47/48): `## ADR-N: title`, `**Status:** Accepted (Phase X; implements ...)`, `**Decision:**`, `**Trade-off:**`, `**Revisit if:**`. Replace "Not yet decided" (`:2276`; CONTEXT cites `:343-347`, stale) with resolved/deferred items. Traceability table must cover R-01..R-52 (RESEARCH F-6), not R-40.
- **README acknowledgements** (R-39): stay as Phase 6 wrote them; checked by `src/ai/tests/test_datasets_docs.py`; Phase 18 adds only the paper citation and licence list.
- **PLAN pointer**: keep the existing note (`docs/PLAN.md:6-15`).

---

## Shared Patterns

### Absolute-only, CWD-free paths (R-25 / R-42)
**Source:** `src/ai/wsi_ai/runtime/paths.py:83-101, 109-122, 154`
**Apply to:** every script, CLI and test in this phase.
```python
def _env_dir(var, default, environ=None) -> Path:
    value = (os.environ if environ is None else environ).get(var)
    if value is None or value == "":
        return default()
    path = Path(value).expanduser()
    if not path.is_absolute():
        raise PathConfigError(f"{var} must be an absolute path; unset it to use the repository default.")
    return path
```
`data_root()` is `repo_root()/"data"` and not overridable (`paths.py:120-122`); in a clone it is the clone's empty `data/`, so every real-data step must export the matching `WSI_*` variable. Backend `Settings` defaults are CWD-relative (`app/core/config.py:30`): pass explicit helper-derived directories.

### Single-JSON CLI with typed exit codes
**Source:** `src/ai/wsi_ai/knowledge/errors.py:47-51, 298-343` (`run_cli`); download CLI `experiments/datasets/tcga_nsclc/download.py:299-375`.
**Apply to:** `release.py`, `maintenance.py`, `doctor.py`, `perf_triage.py`, `reproduce_v1.py`, `check_report_sources.py`. Never copy a child's `paths{}` block (absolute) into a committed file.

### Committed-JSON privacy gate
**Source:** `src/ai/wsi_ai/privacy.py:327-345` (`scan_committed_json`, `assert_committed_json_clean`); guard test `experiments/tests/test_benchmark_json_hygiene.py:35-50, 99-124`.
**Apply to:** every committed JSON/YAML Phase 18 writes (`experiments/benchmarks/*.json`, `docs/test-counts.json`, `release_v1.yaml`). Never edit `privacy.py` (hashed into `RULESET_SHA256`, `ruleset.py:111`).

### Public-payload leak scanning
**Source:** `privacy.scan_public_payload` (`privacy.py:240-267`) and `src/backend/tests/test_tcga_redaction.py:74-87`.
**Apply to:** `test_no_path_leaks.py`, demo-smoke output checks, doctor output checks.

### Test isolation (R-40)
**Source:** `src/backend/tests/conftest.py:94-` (`_isolate_wsi_env` autouse: Ollama at `http://127.0.0.1:9`, jobs/eval-locks/splits/runs/processed/models in tmp) and `settings` fixture (`:60-71`).
**Apply to:** all new backend tests. Scripts that start an app additionally use temp assistant and audit paths.

### Torch-free import proof
**Source:** `src/ai/tests/test_datasets_torch_free.py:23-110` (fresh interpreter per module, `HEAVY` tuple, stdlib-only assertion).
**Apply to:** `release.py`, `maintenance.py`, `report_sources.py` and the backend scripts that must stay torch-free.

### Load a non-package script as a module in tests
**Source:** `src/backend/tests/test_seed_e2e_fixture.py:22-34`.
**Apply to:** `test_setup_scripts.py`, `test_doctor.py`, `test_docs_consistency.py` (for `reproduce_v1.STEPS`), `test_collect_test_counts.py`, `test_demo_smoke.py`.

### Lock-aware tmp pruning
**Source:** `knowledge/index_store.py:554-585`, test `src/ai/tests/test_knowledge_index_activate_prune.py:262-292`.
**Apply to:** `maintenance.py` and its test.

---

## No Analog Found

| File | Role | Data Flow | Reason |
|---|---|---|---|
| `scripts/bootstrap.sh`, `scripts/run_demo.sh` | shell | process lifecycle | No `.sh` file is tracked and `scripts/` does not exist; follow D-21/D-23 and RESEARCH Pitfall 14. |
| `reproduce_v1.STEPS` structure | orchestrator-as-data | batch | No step-table orchestrator exists; compose the analogs above and RESEARCH Pattern 2 / Code Examples. |
| `collect_test_counts.py` parsers | CLI | batch | Only RESEARCH snippets (junit, vitest JSON field names) exist; Playwright JSON field names are partly assumed (RESEARCH). |
| Phase 14/15/17 consumers (`workers.errors.KNOWN_ERROR_CODES`, `settings_factory.make_test_settings`, `LLMStatusService`, `records.config_fingerprint`, `rag_run.*_payload`, `resource_sampler.py`, `report_render.json`, `systems_v1.json`) | contracts | various | Not in code yet (14/15 CONTEXT only, 17 PLANs only). Contract owners: 14 D-11/D-17/D-18/D-36 CONTEXT, 17-05/17-08/17-35 PLANs. Inject behind seams and skip-with-reason until landed. |
| Real-gate artefacts (real `data/indexes/rag`, `data/knowledge/raw`, `release.index_id`) | data | n/a | Absent on this host (RESEARCH F-3); use the Phase 11 fixture corpus with `WSI_ALLOW_SYNTHETIC_CORPUS=1`, labelled SYNTHETIC-TESTED. |

## Metadata

**Analog search scope:** `src/backend/{scripts,app,tests}`, `src/ai/wsi_ai/{runtime,knowledge,generation/safety,privacy}`, `src/ai/tests`, `experiments/{tests,benchmarks,spikes,datasets}`, `docs/`.
**Files read this session:** about 22 (plus grep over the tree). Not opened, flagged for the executor to read before copying: `experiments/benchmarks/heatmap_overhead.py`, `benchmark_feature_extraction.py`, `experiments/tests/test_spike_constraints.py`, `experiments/spikes/spikelib.py`.
**Pattern extraction date:** 2026-10-21
