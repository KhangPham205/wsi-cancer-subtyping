# Phase 7: Baseline MIL on real data - Pattern Map

**Mapped:** 2026-10-15
**Files analyzed:** 40 (new + modified, from 07-CONTEXT plan_breakdown and 07-RESEARCH Wave 0)
**Analogs found:** 38 / 40 (frontend/backend edits extend in place; not deep-read, see notes)

REPO = `/media/Data/MyDocuments/D/Lecture/SE374_ComputerVisionInMedical/02. project/wsi-cancer-subtyping` (path has spaces; quote it).

## Discrepancies the planner must handle

1. **Isolation fixture lives in `experiments/conftest.py`, NOT `experiments/tests/conftest.py`.** CONTEXT 07-01 says to extend `experiments/tests/conftest.py`. That file (27 lines) is Phase 4's `sys.path` shim only. The `_isolate_wsi_env` autouse fixture is in `experiments/conftest.py` (RESEARCH Wave 0 C-06 names the right file). The same fixture is at `src/ai/tests/conftest.py:190` and `src/backend/tests/conftest.py:104`. All three currently set only `WSI_OLLAMA_HOST, WSI_JOBS_DIR, WSI_EVAL_LOCKS_DIR, WSI_SPLITS_DIR, WSI_EXPERIMENTS_RUNS_DIR`. Their docstrings already say "07-01 adds `WSI_PROCESSED_DIR` and `WSI_MODELS_DIR`".
2. **Phase 5 is already implemented in the tree** (`runtime/gpu_session.py`, `evaluation/{protocol,run_manifest,test_lock,stats,calibration}.py`, `training/runner.py` with `run_training`, `models/checkpoint.py`). Phase 7 modifies/extends these, so "created by 05-0x" wording in CONTEXT is satisfied. `tasks/cv_freeze.py`, `datasets/cohort_batch.py`, `evaluation/{cv_analysis,bias}.py`, `models/model_card.py` do not exist yet. `experiments/{freeze_cv_split,run_cv,analyze_cv,refit_model}.py` do not exist yet.
3. `tasks/splits.py` is 1331 lines (holds `make_cv_split`, `SITE_CV_5X3`, `write_cv_split`, `load_cv_split`). Grep before reading; `cv_freeze.py` must call it once and add no serialiser.

## File Classification

| New/Modified File | Role | Data Flow | Closest Analog | Match |
|---|---|---|---|---|
| `src/ai/wsi_ai/datasets/cohort_batch.py` (new) | utility (torch-free) | transform/batch | `src/ai/wsi_ai/privacy.py` + `datasets/slide_qc.py` | role-match |
| `src/ai/tests/test_cohort_batch.py` (new) | test | unit | `src/ai/tests/test_calibration.py` | role-match |
| `experiments/prepare_features.py` (mod) | CLI script | batch + file-I/O | itself; exit-code table from `experiments/train_mil.py:92-109` | exact |
| `experiments/tests/test_prepare_features_batch.py` (new) | test | script | `experiments/tests/test_experiment_scripts.py:142` | exact |
| `experiments/conftest.py`, `src/ai/tests/conftest.py`, `src/backend/tests/conftest.py` (mod) | test config | env isolation | themselves | exact |
| `experiments/tests/test_benchmark_json_hygiene.py` (mod, C-03) | test | scan | itself | exact |
| `src/ai/tests/fixtures/eval_protocol_template.yaml` + `test_eval_protocol_template.py`, `test_run_manifest.py:53` (mod, C-02) | test fixture | file-I/O | existing tests | exact |
| `src/ai/wsi_ai/training/runner.py` (mod: `CVContext`, `CVUnitSpec`, `CVUnitResult`, `run_cv_unit`, `run_refit`) | service | request-response | `TrainingContext` / `run_training` in same file | exact |
| `src/ai/wsi_ai/evaluation/protocol.py` (mod: `check_amendment`, `record_pilot_g`) | utility (torch-free) | validate/transform | itself | exact |
| `src/ai/wsi_ai/tasks/cv_freeze.py` (new) | service | file-I/O | `tasks/splits.py` writers | role-match |
| `experiments/freeze_cv_split.py` (new) | CLI | file-I/O | `experiments/register_model.py` (small CLI, exit 2/3) | role-match |
| `experiments/run_cv.py` (new) | CLI | batch/training | `experiments/train_mil.py` | exact |
| `experiments/analyze_cv.py` (new) | CLI | transform/report | `experiments/train_mil.py` report block + `evaluation/calibration.py` | role-match |
| `src/ai/wsi_ai/evaluation/cv_analysis.py`, `bias.py` (new) | utility (torch-free) | transform | `evaluation/calibration.py`, `evaluation/stats.py` | exact |
| `src/ai/tests/test_cv_runner.py`, `test_eval_protocol.py`, `test_cv_freeze.py`, `test_cv_analysis.py`, `test_bias_checks.py` (new) | test | unit | `test_training_runner.py` (`build_world`, `write_cache`), `test_cv_splits.py:_site_rows`, `test_calibration.py` | exact |
| `experiments/tests/test_run_cv.py`, `test_refit_register.py` (new) | test | script e2e | `experiments/tests/test_train_mil_contracts.py`, `test_experiment_scripts.py` | exact |
| `src/ai/wsi_ai/models/model_card.py` (new) | model/utility (torch-free) | file-I/O | `models/checkpoint.py` contract + `privacy.py` scan | role-match |
| `experiments/refit_model.py` (new) | CLI | training | `experiments/train_mil.py` + `register_model.py` | role-match |
| `experiments/register_model.py` (mod) | CLI | file-I/O | itself | exact |
| `src/ai/wsi_ai/inference/{pipeline,predictor,results}.py` (mod) | service | request-response | themselves | exact |
| `src/ai/tests/fixtures/confidence_format_cases.json`, `test_confidence_format.py`, `test_model_card.py` (new) | test | unit | `test_calibration.py` | role-match |
| `src/backend/app/schemas/analysis.py`, `services/analysis_service.py`, `tests/test_analysis_api.py` (mod); `src/backend/tests/test_phase7_real_tcga.py` (new) | schema/service/test | request-response | themselves | exact (not deep-read) |
| `src/frontend/src/services/api.ts`, `features/analysis/AnalysisPanel.tsx` + `.test.tsx` (mod) | component | request-response | themselves | exact (not deep-read) |
| `experiments/configs/{tcga_nsclc_v0_cv,tcga_nsclc_shared_hparams}.yaml`, `eval_protocol.yaml` (new/mod) | config | - | `experiments/configs/eval_protocol.yaml`, `train_paper_defaults.yaml` | exact |
| `experiments/benchmarks/tcga_resnet_pilot.json`, `docs/phase7-report.md`, `.planning/research/SUMMARY.md` | data/doc | - | existing benchmark JSONs | role-match |

## Pattern Assignments

### `experiments/prepare_features.py` (modify) - CLI, batch

**Analog:** itself (225 lines). Keep these pieces; extend rather than rewrite.

**Existing lease/exit pattern to preserve and reorder (lines 112-170):** validate before any CUDA call, then `gpu_session`, `resolve_device` inside it, `GpuBusyError` -> `GPU_BUSY_EXIT_CODE`:
```python
try:
    validate_lease_mode(args.gpu_lease, args.device)  # before any CUDA call (R-26)
except GpuLeaseConfigError as exc:
    print(str(exc), file=sys.stderr)
    return 2
...
with gpu_session(device=args.device, mode=args.gpu_lease, holder_kind="cli",
        holder_id=f"prepare_features:{os.getpid()}", purpose="batch_features",
        wait_s=args.lease_wait_s, ollama_host=args.ollama_host,
        min_free_bytes=int(args.min_free_vram_gib * 1024**3)) as session:
    device = resolve_device(args.device)
...
except GpuBusyError as exc:  # never fall back to CPU (D-46, XR-12)
    print(json.dumps({"error": "gpu_busy", "reason": exc.reason, "message": str(exc)}), file=sys.stderr)
    return GPU_BUSY_EXIT_CODE
```
**Per-slide row (lines 128-150):** a `row = {...}` dict, `try/except Exception` -> `row |= {"status": "failed", "error": ...}`. Phase 7 keeps legacy keys (`slide_id, slide_ref, status, extraction_id, manifest_reused, patch_count, feature_id, feature_cache_hit`; the existing synthetic test must stay green) and adds `code` via `cohort_batch.classify_failure`, using `redact_error` for any text. Committed pilot JSON must contain no `error` text.
**Progress hook:** `session.lease.update_holder(progress={"done": i, "total": n})`.
**Report write (line ~190):** `args.report.parent.mkdir(parents=True, exist_ok=True)`; Phase 7 must write only repo-relative paths (R-43). Use `wsi_ai.runtime.paths.resolved_paths_summary` / `gpu_lock_path` for stdout; test asserts no absolute path in the written file.
**Imports:** top-level `torch`-using modules are imported here (script), but `cohort_batch` must stay torch-free.
**Gotcha:** the "lease+unload precede `resolve_device`" test monkeypatches `GpuLease/unload/headroom/resolve_device` in-process via `main()`; `experiments/tests/conftest.py` puts `experiments/` on `sys.path` so `import prepare_features` works.

### `src/ai/wsi_ai/datasets/cohort_batch.py` (new) - utility, torch-free

**Analog:** `src/ai/wsi_ai/privacy.py` (profiles) and the Phase 6 `datasets/tcga_nsclc.py` (`PREPARE_FAILURE_REASONS`; `REPLACEABLE_CODES` must equal `set(...)`; not read, grep before use).
**Privacy wrappers (privacy.py 215-226, 284-288):**
```python
def assert_public_payload_clean(obj, *, url_fields=(), forbid_internal_ids=False) -> None:
    findings = scan_public_payload(obj, url_fields=url_fields, forbid_internal_ids=forbid_internal_ids)
    if findings: raise PrivacyLeakError(findings)
def assert_committed_json_clean(obj) -> None: ...
def artifact_ref(name: str, sha256: str) -> dict[str, str]:  # {"artifact": name, "sha256": sha256}
```
`assert_public_json` must be a pure delegate to `assert_committed_json_clean` (a spy test checks it; no own flags). `write_cohort_extractions` uses the registry profile `assert_public_payload_clean` (ids allowed; barcodes/UUIDs/`.svs`/abs paths rejected), writes canonical bytes + `.sha256` sidecar, refuses different content on rerun. Findings carry a JSON pointer and kind only, never the matched text; mirror this in `redact_error`.
**Torch-free test:** copy `test_calibration.py:82-89`:
```python
code = ("import sys, wsi_ai.evaluation.calibration as c, wsi_ai.evaluation.metrics;"
        "assert 'torch' not in sys.modules, 'torch imported';")
done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
assert done.returncode == 0, done.stderr
```
Apply to `cv_analysis, bias, protocol, cv_freeze, cohort_batch, model_card, inference.results` (one subprocess test in `test_cv_analysis.py::test_modules_import_without_torch`). Defer `scipy`/`numpy` heavy imports as `calibration` does.

### `experiments/run_cv.py`, `freeze_cv_split.py`, `analyze_cv.py`, `refit_model.py` (new) - CLI

**Analog:** `experiments/train_mil.py` (542 lines), `register_model.py` (small).
**Exit-code table (train_mil.py 92-109):**
```python
# Shared exit-code table (07 D-05): 0 ok, 2 config, 3 integrity, 4 test access refused,
# 5 gpu_busy, 6 missing features. Neither 5 nor 6 ever falls back to training on the CPU.
EXIT_OK = 0; EXIT_CONFIG = 2; EXIT_INTEGRITY = 3; EXIT_TEST_REFUSED = 4; EXIT_MISSING_FEATURES = 6
class CliError(Exception):
    def __init__(self, code, message, payload=None): ...
```
Reuse the table (5 = `GPU_BUSY_EXIT_CODE`; refit adds 7/8 per RESEARCH). Do not import from `train_mil` across scripts unless tests prove it; duplicating the small constants is acceptable, a shared helper in `wsi_ai` is better.
**main wrapper (train_mil.py 522-542):**
```python
args = ap.parse_args(argv)
try:
    return _run(args)
except CliError as exc:
    print(json.dumps(exc.payload) if exc.payload is not None else str(exc), file=sys.stderr)
    return exc.code
if __name__ == "__main__": sys.exit(main())
```
**Lease args:** `add_gpu_lease_arguments(ap, default_min_free_gib=...)`, then `ap.set_defaults(gpu_lease=None, lease_wait_s=None, ollama_host=None, min_free_vram_gib=None)` so config `lease:` applies. `run_cv.py` uses ONE `gpu_session` per invocation (caller-held lease) and calls `run_cv_unit` inside it.
**Preflight before lease (train_mil.py 380-390):** `_preflight_features(...)` first (exit 6, counts only), then `with gpu_session(device=..., mode=..., holder_kind="cli", holder_id=f"train_mil:{os.getpid()}", purpose="training", ...)`.
**Test lock (train_mil.py ~262):** `lock = TestLock(task_id, test_set_sha256(test_ids))`; for CV use `TestLock.from_cv_split_dict(cv_split)` (test_lock.py:106); key is `test_set_sha256`. CV dev runs never grant access: `test_access_count: 0`, `test_ids_absent: true`. Refusal prints `{"error": "test_access_refused", "reason": ..., "message": ...}` to stderr and returns 4.
**Run manifest write (train_mil.py 486-508):**
```python
write_run_manifest(run_dir, run_id=run_id, kind="train", honesty_level=honesty_level_for(provenance),
    config_path=cfg_path, config_sha256=config_sha,
    data={"task_id": ..., "dataset_sha256": ..., "source": task.dataset_manifest.name},
    split={"kind": "single", "sha256": ..., "test_set_sha256": ...},
    models=[{"model_id":..., "role":"trained", "weights_sha256":...}], encoders=..., seeds={...},
    gpu_lease=lease_summary, test_access={"status":..., "test_access_count":..., "test_set_sha256":...})
```
Signature (run_manifest.py 223-243): keyword-only; `extra` keys must not collide with `_CORE_KEYS`; `assert_run_dir_allowed(run_dir)` confines to `WSI_EXPERIMENTS_RUNS_DIR`; `assert_no_absolute_paths(payload)` runs at write time; atomic write via `mkstemp` + `os.replace`. It requires a loadable protocol (`load_protocol(..., require_frozen=False)`) so tests need the isolated protocol fixture (C-02). For CV use `split={"kind": "cv", ...}` and put per-unit info under `extra`. Use `make_run_id(kind, config_sha256)` and `RUN_ID_PATTERN`.
**Stdout summary:** `resolved_paths_summary(run_dir=..., gpu_lock=gpu_lock_path())`.
**register_model.py exit pattern (refit/register):** refuse synthetic (exit 2), refuse overwrite (exit 3), copy to `.{model_id}.tmp-{uuid8}` then `rename`:
```python
tmp = args.models_dir / f".{contract.model_id}.tmp-{uuid.uuid4().hex[:8]}"
shutil.copytree(args.checkpoint, tmp); tmp.rename(target)
```
Existing test of it must stay green; keep CLI args, add card/calibration handling (format 1.1, `calibration` T validated by `_validate_calibration` in `checkpoint.py:483`).
**`train_mil.py` D-03d guard:** add deny-by-default (cohort/test rows -> exit 4) as a check at the start of `_run`, raising `CliError(EXIT_TEST_REFUSED, ...)`. The synthetic tests (`test_experiment_scripts.py`, `test_train_mil_contracts.py`) must not break.

### `src/ai/wsi_ai/training/runner.py` (modify) - service

**Analog:** same file. Frozen-dataclass subclassing rule (docstring lines 12-16): any consumer context MUST be `@dataclass(frozen=True)` and add only fields **with defaults**:
```python
@dataclass(frozen=True)
class CVContext(TrainingContext):
    ...  # defaulted fields only
```
`run_training` (line 192) and `evaluate_ids` (145) read only base fields and never evaluate a set they were not handed; `run_cv_unit` must go through `run_training`, not through `train_mil` directly, and the caller holds the lease. Test-id guard: reject any id in the test partition before calling. `torch`/`yaml` are imported at the top of this module, so it is NOT torch-free (keep out of the torch-free import test). Use `MissingFeaturesError` (message carries counts only, SF-6) and `FeatureIdentityError`. OOF rows are keyed by `patient_key`, not patient id or slide file name. `load_training_defaults` / `merge_training_config` supply `training_defaults_sha256` inputs; lr has no default and must come explicitly.

### `src/ai/wsi_ai/evaluation/protocol.py` (modify) - utility, torch-free

**Analog:** same file. Add `check_amendment`, `record_pilot_g` beside `load_protocol` / `protocol_file_sha256` (lines 170-190). Conventions: `ProtocolError(list[str])` of problems; messages never echo values; `yaml.safe_load` only; `REQUIRED_KEYS` list at line 23 (`schema, protocol_version, status, primary_metric, hypotheses, alpha, multiplicity, ci, bootstrap, ece_bins, calibration, deployed_variant, cv, test, amendments`); `_STATUSES = ("template", "frozen")`; `validate_protocol(data, require_frozen=...)` returns sorted problem strings. Sha is over file bytes (comments count), so `record_pilot_g` must not rewrite the frozen v1 file; it writes `tcga_nsclc_shared_hparams.yaml` and the user commits v2.
**C-02 hazard:** `write_run_manifest` reads the live `eval_protocol_path()`. Once v1 is frozen the Phase 5 template tests break, so move them to `src/ai/tests/fixtures/eval_protocol_template.yaml` (monkeypatch `eval_protocol_path` or `WSI_*` env) BEFORE the real freeze.

### `src/ai/wsi_ai/evaluation/cv_analysis.py`, `bias.py` (new) - utility, torch-free

**Analog:** `evaluation/calibration.py` (287 lines) and `stats.py` (649). Torch-free at import and `scipy` lazily imported (see calibration test). Delegate to Phase 5 `stats` (`corrected_cv_mean_ci`, `monte_carlo_p_value`, bootstrap) rather than re-implementing; tests include a hand-computed value (J=15, ratio 0.25 -> factor 0.31667) and planted-signal recovery (T = 2.5 +/- 0.2). Fit temperature with `calibration.fit_temperature`, apply with `apply_temperature`, headline via `calibration` summary (test at `test_calibration.py:93`, planted data helper `_planted(n=500)`).

### `src/ai/wsi_ai/tasks/cv_freeze.py` + `experiments/freeze_cv_split.py` (new)

**Analog:** `tasks/splits.py` (grep for `def make_cv_split|SITE_CV_5X3|def write_cv_split|def load_cv_split|cv_split_canonical_bytes|CVConfig`). One `make_cv_split` call, Phase 5 I/O only (no new serialiser), byte-identical `--verify`, extras under `extra`, `sensitivity` hook for Phase 9. Split files go under `WSI_SPLITS_DIR` via `wsi_ai.runtime.paths.splits_dir()`; git-ignored. Do not copy the split into run dirs.

### `src/ai/wsi_ai/models/model_card.py` (new) - torch-free, file-I/O

**Analog:** `models/checkpoint.py` (`CheckpointContract`, `read_contract`, `_sha256`, `_validate_calibration`) and `privacy.assert_*`. Weights-sha binding: card stores the checkpoint `weights_sha256`; stale/invalid card -> return `None` (do not raise) in the reader; scan the card with `assert_public_payload_clean` before write. Must be importable without torch.

### `src/ai/wsi_ai/inference/{pipeline,predictor,results}.py` (modify)

**Analog:** `results.py` (torch-free; used by the API process reader). Add `model_confidence()` and `format_confidence_percent()` here, stdlib only. Keep `compute_inference_id(feature_id, model_id, model_weights_sha256)` unchanged (id must not change). No `calibrated` key in `result.json`; add the calibrated fields. Test against shared `fixtures/confidence_format_cases.json` (13 rows incl. trap rows), reused by Phases 10/13/15/17 so keep that file's schema stable.

### Tests: new `src/ai/tests/test_*.py` and `experiments/tests/test_*.py`

- **Fixtures to reuse:** `src/ai/tests/test_training_runner.py:65 write_cache(processed, slide_id, label, rng, *, encoder_id, dim, n, ...)`, `:93 build_world(tmp_path, encoders=(("enc_a", 16),), task=None)`, and `src/ai/tests/test_cv_splits.py:292 _site_rows(n_dev, n_test, per_class, with_fold, fold_r1)`. Build the shared synthetic site cohort (8 sites x 6 patients, `split/site_id/fold`, pinned `extraction_id`) in a helper module (or `conftest`) importable by both suites. `experiments/tests/conftest.py` already puts `src/ai/tests` on `sys.path` (so `import gdc_fixtures` works), so the shared fixture can live in `src/ai/tests/` and be imported from the experiments suite, as Phase 6 does.
- **Skip-guard (test_experiment_scripts.py:138-142):**
```python
WEIGHTS = REPO / "data" / "models" / "encoders"
@pytest.mark.skipif(not (WEIGHTS / "resnet50_trunc_imagenet").is_dir(), reason="encoder weights not installed")
```
  `test_prepare_features_batch.py` uses this; it runs with `--device cpu --gpu-lease off` on synthetic TIFFs written with `tifffile.TiffWriter(..., tile=(256,256))` plus a pyramid level (`subfiletype=1`), rows via `compute_slide_id`.
- **Isolation fixture (all three conftests), extend in place:**
```python
@pytest.fixture(autouse=True)
def _isolate_wsi_env(tmp_path, monkeypatch):
    monkeypatch.setenv("WSI_OLLAMA_HOST", "http://127.0.0.1:9")
    monkeypatch.setenv("WSI_JOBS_DIR", str(tmp_path / "jobs"))
    monkeypatch.setenv("WSI_EVAL_LOCKS_DIR", str(tmp_path / "eval_locks"))
    monkeypatch.setenv("WSI_SPLITS_DIR", str(tmp_path / "splits"))
    monkeypatch.setenv("WSI_EXPERIMENTS_RUNS_DIR", str(tmp_path))
    # ADD (07-01): WSI_PROCESSED_DIR=tmp_path/"processed", WSI_MODELS_DIR=tmp_path/"models"
```
  Note `WSI_EXPERIMENTS_RUNS_DIR` is `tmp_path` itself; processed/models must be absolute tmp paths and must not be created under CWD (test of CWD independence).
- **Benchmark hygiene (C-03):** `experiments/tests/test_benchmark_json_hygiene.py` loops `BENCHMARKS.glob("*.json")` and runs `spikelib.sanitize(obj, forbid_internal_ids=True)`; edit the envelope test to accept `bench-tcga-prepare/1.0`. A failure names file and pointer, never matched text; follow this when writing new assertions.
- **Subprocess script tests:** call `main(argv)` in-process for monkeypatch-based ordering tests, `subprocess.run([sys.executable, script, ...])` for CWD/exit-code tests (see `test_gpu_lease_cli.py`, `test_train_mil_contracts.py` for exact style; not re-read here).

### Backend / frontend (modify)

`src/backend/app/{schemas/analysis.py,services/analysis_service.py}`, `tests/test_analysis_api.py`, and `src/frontend/src/{services/api.ts,features/analysis/AnalysisPanel.tsx,AnalysisPanel.test.tsx}` extend existing files; read each in full at plan time. Constraints: API process stays torch-free (it reads results via `inference/results.py`), result passthrough without a `calibrated` key, `/api/models` gets a card summary through `model_card` reader, and API bodies pass `assert_public_payload_clean`. `test_phase7_real_tcga.py` must be skip-guarded (model, label CSV, extractions registry, slide caches, lease free).

## Shared Patterns

### Torch-free import discipline
**Source:** `src/ai/tests/test_calibration.py:82-89` (subprocess `-c` import check).
**Apply to:** `cohort_batch, cv_analysis, bias, protocol, cv_freeze, model_card, inference.results`. Not `training/runner.py` (imports torch at top).

### Privacy scans
**Source:** `src/ai/wsi_ai/privacy.py` (`assert_public_payload_clean`, `assert_committed_json_clean`, `artifact_ref`, `PrivacyLeakError`). Committed JSON = role labels + aggregates + `artifact_ref` only (no `slide_/ext_/feat_/inf_/job_` ids, `pat_<16hex>` keys, barcodes, UUIDs, file names, paths, `experiments/runs/` strings). Registry/runs-ignored artifacts use the lighter `assert_public_payload_clean` profile.

### Run manifest and run-dir confinement
**Source:** `evaluation/run_manifest.py:223-294` (`write_run_manifest`, atomic write, `assert_run_dir_allowed`, `assert_no_absolute_paths`), `train_mil.py:486-508`. Every CLI that produces a run dir writes one; use `update_run_manifest(run_dir, **changes)` for later status.

### Held-out test lock
**Source:** `evaluation/test_lock.py` `TestLock(task_id, test_set_sha256)`, `from_cv_split_dict`, `write_test_access_record`; refusal -> exit 4. `__test__ = False` is set on the class to avoid pytest collection.

### GPU lease
**Source:** `runtime/gpu_session.py` (`gpu_session`, `add_gpu_lease_arguments`, `validate_lease_mode`, `GPU_BUSY_EXIT_CODE`), `runtime/paths.py` (`gpu_lock_path`, `resolved_paths_summary`, `eval_protocol_path`, `splits_dir`, `resolve_run_dir`). Phase 7 does not modify `gpu_lease.py` or `paths.py`. Never fall back to CPU silently (`--device auto` with no CUDA and no `--allow-cpu` -> exit 2).

### Exit codes
0 ok, 1 per-slide failures (prepare), 2 config, 3 integrity/overwrite refused, 4 test access refused, 5 gpu busy, 6 missing features; refit adds 7/8 (RESEARCH).

### Paths
Resolve CLI path args against `repo_root()`; never CWD (R-25); persisted reports hold repo-relative paths only.

## No Analog Found

| File | Role | Data Flow | Reason |
|---|---|---|---|
| `src/ai/wsi_ai/evaluation/bias.py` | utility | transform | No site/strata probe exists; use RESEARCH algorithms, `calibration.py` for module style |
| `experiments/analyze_cv.py` REPORT.md generator | CLI | report generation | No existing markdown report writer; mimic `train_mil.py` report block + JSON summaries |

## Metadata

**Analog search scope:** `src/ai/wsi_ai/**`, `src/ai/tests`, `experiments/*.py`, `experiments/tests`, `experiments/conftest.py`, `src/backend/{app,tests}` (listing only).
**Files read:** prepare_features.py, train_mil.py (excerpts), register_model.py, protocol.py (excerpts), run_manifest.py (excerpts), privacy.py (excerpts), test_lock.py (excerpt), runner.py (header + defs), results.py (header), conftest files, test_benchmark_json_hygiene.py (header), test_calibration.py (excerpt).
**Not deep-read:** `tasks/splits.py`, `stats.py`, `calibration.py` bodies, backend and frontend files, `datasets/tcga_nsclc.py` (planner/executor should grep first).
**Pattern extraction date:** 2026-10-15
