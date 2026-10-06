# Phase 5: Training & evaluation contracts - Pattern Map

**Mapped:** 2026-10-06
**Files analyzed:** 41 (new + modified)
**Analogs found:** 36 / 41 (5 have no in-repo analog; use RESEARCH.md)

All analog paths below were verified git-tracked (`git ls-files`). Line numbers are the Phase-3 tree at HEAD (Phase 4 not executed; they shift where Phase 4 edits `patch_manifest.py`, `.gitignore`, `experiments/tests/`).

## File Classification

| New/Modified File | Plan | Role | Data Flow | Closest Analog | Match |
|---|---|---|---|---|---|
| `src/ai/wsi_ai/tasks/task_config.py` (M) | 05-01 | model/config | transform | itself (`:41-92`) | exact |
| `src/ai/wsi_ai/tasks/labels.py` (M) | 05-01 | model + validator | CRUD/transform | itself (`:112-200`) | exact |
| `src/ai/wsi_ai/tasks/splits.py` (M) | 05-01 | service | batch/transform | itself (`:89-196`) | exact |
| `src/ai/wsi_ai/models/checkpoint.py` (M) | 05-02 | model/contract | file-I/O | itself (`:39-290`) | exact |
| `src/ai/wsi_ai/models/factory.py` (N) | 05-02 | factory | request-response | `models/checkpoint.py` `load_checkpoint` (`:263-290`) + `models/abmil.py` | role-match |
| `src/ai/wsi_ai/models/__init__.py` (M) | 05-02 | barrel | - | itself | exact |
| `src/ai/wsi_ai/training/bag_dataset.py` (M) | 05-02 | dataset | file-I/O | itself (`:70-165`) | exact |
| `src/ai/wsi_ai/inference/results.py` (M) | 05-02 | utility | transform | itself (`:25-31`) | exact |
| `src/ai/wsi_ai/inference/pipeline.py` (M) | 05-02 | service | request-response | itself (`:87-103`) | exact |
| `src/ai/wsi_ai/runtime/paths.py` (N) | 05-04 | utility/config | transform | `backend app/core/config.py:22-33` (env names) + `runtime/device.py` (stdlib error style) | partial |
| `src/ai/wsi_ai/runtime/filelock.py` (N) | 05-04 | utility | file-I/O | `features/feature_store.py` `_FileLock` (`:259-296`) | exact (move) |
| `src/ai/wsi_ai/runtime/gpu_lease.py` (N) | 05-04 | service | event-driven/file-I/O | `feature_store._FileLock` + `urllib` stdlib | partial |
| `src/ai/wsi_ai/runtime/gpu_session.py` (N) | 05-04 | context manager | request-response | `workers/analysis_worker.py:179-209` (try/finally) | partial |
| `src/ai/wsi_ai/runtime/device.py` (M) | 05-04 | utility | request-response | itself (`:54-128`) | exact |
| `src/ai/wsi_ai/workers/analysis_worker.py` (M) | 05-04 | controller (worker) | request-response | itself (`:136-209`) | exact |
| `src/ai/wsi_ai/evaluation/metrics.py` (M) | 05-04 | utility | transform | itself (`:22-124`) | exact |
| `src/ai/wsi_ai/evaluation/{calibration,uncertainty,stats}.py` (N) | 05-04 | utility | transform | `evaluation/metrics.py` (NumPy-only, None-on-degenerate) | role-match |
| `src/ai/wsi_ai/evaluation/{protocol,run_manifest,test_lock}.py` (N) | 05-04 | service | file-I/O | `models/checkpoint.py` `save_checkpoint` (atomic write, sha256, schema/version) | role-match |
| `experiments/configs/eval_protocol.yaml` (N) | 05-04 | config | - | `experiments/configs/train_abmil.yaml` | role-match |
| `experiments/configs/train_paper_defaults.yaml` (N) | 05-03 | config | - | `experiments/configs/train_abmil.yaml` | role-match |
| `src/ai/tests/fake_ollama.py` (N) | 05-04 | test helper | request-response | none | none |
| `src/ai/tests/conftest.py`, `src/backend/tests/conftest.py` (M) | 05-04 | test config | - | themselves | exact |
| `experiments/tests/conftest.py` (N or M) | 05-04 | test config | - | `src/ai/tests/conftest.py` | role-match |
| `src/backend/tests/test_paths_parity.py` (N) | 05-04 | test | request-response | `src/backend/tests/conftest.py` `settings` fixture | partial |
| `experiments/prepare_features.py`, `benchmarks/benchmark_feature_extraction.py` (M) | 05-04 | CLI | batch | themselves | exact |
| `experiments/benchmarks/gpu_lease_live_check.py` (N) | 05-04 | CLI | event-driven | `benchmark_feature_extraction.py` | role-match |
| `src/ai/wsi_ai/training/trainer.py` (M) | 05-03 | service | batch | itself (`:97-226`) | exact |
| `src/ai/wsi_ai/training/runner.py` (N) | 05-03 | service (seam) | batch | `experiments/train_mil.py` (logic to extract) | exact (extract) |
| `experiments/train_mil.py` (M) | 05-03 | CLI | batch | itself | exact |
| tests: `test_tasks_and_splits.py`, `test_abmil_and_checkpoint.py`, `test_training.py`, `test_metrics_and_device.py`, `test_worker.py`, `test_experiment_scripts.py`, new `test_contract_regression_pins.py` | all | test | - | existing files (extend) | exact |

## Pattern Assignments

### `tasks/task_config.py` (M, 05-01): SITE grouping, `extra` emission, `public_task_dict`

Analog: itself. Extend `GroupingStrategy` (`:41-46`) and `to_dict` (`:79-92`).

```python
class GroupingStrategy(str, Enum):
    PATIENT = "patient"
    SLIDE = "slide"          # add: SITE = "site"
...
def to_dict(self) -> dict[str, Any]:
    return {"task_id": ..., "dataset_manifest": str(self.dataset_manifest) if self.dataset_manifest else None,
            ..., "model_id": self.model_id}   # add "extra": deep JSON-safe copy (D-08)
```
`TaskConfig` is `@dataclass(frozen=True)` with `extra: dict = field(default_factory=dict)` and `__post_init__` raising `TaskConfigError("; ".join(errors))`. `public_task_dict` is a new module-level function beside `load_task_config` (`:174-186`). Pitfall: `load_task_config` uses `path.read_text()` with no encoding.

### `tasks/labels.py` (M, 05-01): `site_id`, `fold`, `patient_key`, key-only warnings

Analog: itself. Accumulate-errors validation (`errors: list[str]`, raise one `LabelValidationError(errors)`), per-row `where = f"line {line_no}"`:

```python
known_cols = set(REQUIRED_COLUMNS) | {"patient_id", "split"}          # :128 -> add "site_id", "fold"
patient = (row.get("patient_id") or "").strip() or None                # row parsing idiom
split = (row.get("split") or "").strip().lower() or None
if split is not None and split not in VALID_SPLITS:
    errors.append(f"{where}: split must be one of {VALID_SPLITS}, got {split!r}.")
...
LabeledSample(slide_id=..., patient_id=patient, split=split,
              extra={k: v for k, v in row.items() if k not in known_cols and k is not None})  # :183
```
Patient-label conflict block (`:188-200`) lists raw ids (`conflicting[:5]`): replace with `patient_key(task_id, pid)` values (D-07). `need = list(REQUIRED_COLUMNS)` + grouping-conditioned required columns (`:118-123`): add the `grouping == SITE` branch the same way.

### `tasks/splits.py` (M, 05-01): CV layer

Analog: itself. Reuse `_stratified_group_split` semantics (`:140-196`): per-class `rng.permutation`, majority-label stratification, `n >= 3` rule, warnings list:

```python
rng = np.random.default_rng(config.seed)
for label in sorted(by_class):
    members = by_class[label]
    order = [members[i] for i in rng.permutation(len(members))]
```
`make_split` (`:89-101`) pattern to mirror for `make_cv_split`: build, call leakage assert, raise `SplitError` on empty partitions, append to `split.warnings`. `assert_no_group_leakage` (`:104-120`) keeps its signature and delegates to `assert_partitions_disjoint`:

```python
raise PatientLeakageError(f"{len(leaking)} group(s) span multiple partitions, e.g. {leaking[:5]}.")  # use patient keys
```
Write `test_make_split_assignments_pinned` BEFORE refactoring (RESEARCH P11). Frozen mapping defaults use `field(default_factory=lambda: MappingProxyType({}))`, not `= MappingProxyType({})` (RESEARCH P3). Canonical JSON bytes written with `write_bytes` (Pattern 2).

### `models/checkpoint.py` (M, 05-02): format 1.1

Analog: itself. Plain `@dataclass` with `extra: dict = field(default_factory=dict)` (`:64-83`); new fields `encoders`, `feature_composition`, `calibration` follow `extra`. `__post_init__` is new and must be tolerant (RESEARCH P12). Keep the multi-key loop style of `check_feature_compatibility` (`:194-214`):

```python
for key in ("encoder_id", "encoder_version", "encoder_weights_sha256", "preprocessing_fingerprint"):
    if identity.get(key) != contract.encoder.get(key):
        problems.append(f"{key}: model expects {contract.encoder.get(key)!r}, features have {identity.get(key)!r}")
```
`check_features_compatibility` loops this per part with prefix `part k (<role>): ` only when >= 2 parts; `check_feature_compatibility` stays a one-part wrapper. Factory dispatch replaces `:285`:

```python
model = ABMIL(ABMILConfig.from_dict(contract.model_config))     # -> build_model(contract.architecture, contract.model_config)
try:
    model.load_state_dict(state, strict=True)
except RuntimeError as exc:
    raise CheckpointError(f"Weights do not match the declared architecture: {exc}") from exc  # keep text (test :175-181)
```
Torch is imported inside `load_checkpoint` only; module stays torch-free.

### `models/factory.py` (N, 05-02)

Analog: lazy-import idiom of `load_checkpoint` (`:267-270`: `import torch` / `from wsi_ai.models.abmil import ABMIL, ABMILConfig` inside the function). Copy: import targets via `"module:Class"` strings resolved with `importlib` inside `build_model`; unknown arch raises `CheckpointError("Unsupported architecture '<x>'.")`. `ABMILConfig.from_dict` (`abmil.py:35-57`) keeps only known keys.

### `training/bag_dataset.py` (M, 05-02)

Analog: itself. `BagRecord` is a frozen dataclass (`:70-78`); add `BagPart` and the defaulted tail fields `parts: tuple[BagPart, ...] = ()`, `extraction_id: str | None = None`. Single-selector path keeps today's loop (`:98-104`):

```python
candidates = [m for m in list_feature_caches(processed_dir, sid) if selector.matches(m)]
if len(candidates) > 1:
    notes.append(f"{sid}: {len(candidates)} compatible feature caches; using newest {candidates[0]['feature_id']}.")
try:
    entry = open_feature_cache(features_root(processed_dir, sid) / chosen["feature_id"])
except FeatureCacheError as exc:
    notes.append(...); missing.append(sid); continue
```
`__getitem__` (`:156-165`) subsample must stay byte-identical for one part and draw ONE `keep` for N parts:

```python
rng = np.random.default_rng([self.seed, self.epoch, i])
keep = np.sort(rng.choice(emb.shape[0], size=self.max_instances, replace=False))
```
Test fixtures: set `created_at`/`extraction_id` explicitly (RESEARCH P13).

### `inference/results.py` (M, 05-02): `bag_feature_key`

Analog: itself (`:25-31`), pure-stdlib, regex constants at module top (`INFERENCE_ID_PATTERN = re.compile(r"^inf_[0-9a-f]{16}$")`). Do not change the formula:

```python
raw = f"{feature_id}|{model_id}|{model_weights_sha256}|{INFERENCE_PIPELINE_VERSION}"
return "inf_" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
```

### `inference/pipeline.py` (M, 05-02)

Analog: itself. Guard after `load_contract` (`:87`), before extraction; error to raise: `IncompatibleCheckpointError(...)` from `models/checkpoint.py` (maps to `incompatible_model` in `classify_error`).

### `runtime/paths.py` (N, 05-04; only plan allowed to create it)

No code analog. Copy conventions: env names from `src/backend/app/core/config.py:22-27` (`env_prefix="WSI_"`); stdlib-only module header and exception style like `runtime/device.py` (`class DeviceUnavailableError(...)` at top). Do not import `wsi_ai.imaging` (it eagerly imports cv2/NumPy, RESEARCH anti-pattern). CLI probe `python -m wsi_ai.runtime.paths --json` exits 2 with message, no traceback.

### `runtime/filelock.py` (N, 05-04): move `_FileLock`

Analog: `src/ai/wsi_ai/features/feature_store.py:259-296` (verbatim to move; `FeatureCacheBusyError` stays as a subclass in `feature_store`):

```python
fd = os.open(self.path, os.O_CREAT | os.O_RDWR, 0o644)
try:
    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
except OSError:
    os.close(fd)
    raise FeatureCacheBusyError(...) from None
self._fd = fd
```
with `try: import fcntl / except ImportError:` O_EXCL fallback. Windows caveats: RESEARCH P5 (skip `fcntl`/`/proc` tests on win32; `os.kill(pid, 0)` is not a liveness probe).

### `runtime/gpu_lease.py` / `gpu_session.py` (N, 05-04)

Partial analog: `workers/analysis_worker.py:179-209` control flow (record failure via `store.fail`, return 1, `finally` cleanup). Copy the lazy-import idiom inside functions and the `release_cuda_memory()` placement (keep inside the session, RESEARCH P16). HTTP: stdlib `urllib.request.build_opener(urllib.request.ProxyHandler({}))` (P14). Unload via `POST /api/generate {"model": name, "keep_alive": 0}`, poll `/api/ps` (P15).

### `runtime/device.py` (M, 05-04): post-init headroom

Analog: itself. Typed errors, torch imported inside functions:

```python
def resolve_device(preference: str = "auto") -> ResolvedDevice:
    import torch
    ...
    if torch.cuda.is_available() and index < torch.cuda.device_count():
        props = torch.cuda.get_device_properties(index)   # :71 = CUDA init
    ...
    if pref_base == "cuda":
        raise DeviceUnavailableError(f"CUDA was explicitly requested but {reason}.")
```
`release_cuda_memory` (`:121-128`) is the cleanup pattern to keep.

### `workers/analysis_worker.py` (M, 05-04): D-45/D-49

Analog: itself. Insert guard + `gpu_session` inside the existing `try` (`:193`), after `set_worker_pid` (`:191`):

```python
store.set_worker_pid(job.job_id, os.getpid())
try:
    result = run_job(job, ThrottledProgress(store, job.job_id))
except BaseException as exc:  # noqa: BLE001 - every failure must be recorded
    code, message = classify_error(exc)
    store.fail(job.job_id, code, message)
    return 1
finally:
    ... release_cuda_memory()
```
`classify_error` table (`:136-176`): imports are inside the function and rows are ordered tuples `(ExcType, "code")`; add `(GpuBusyError, "gpu_busy")` first then `(PathConfigError, "path_config")`, before more general types. Table order matters (subclass first).

### `evaluation/metrics.py` (M, 05-04) and new `evaluation/{calibration,uncertainty,stats}.py`

Analog: `metrics.py:22-124`. Conventions to copy: NumPy-only, `np.asarray(..., dtype=np.float64)`, shape validation with `ValueError(f"y_prob must have shape ({n}, {num_classes}), got {y_prob.shape}.")`, degenerate cases return `None` plus reason (`binary_auroc` returns `(None, "no positive samples")`), additive keys only. SciPy imported inside functions. Reuse `binary_auroc`/`_average_ranks` (Python loop, ~72 us at n=120) in bootstraps. ECE: `idx = clip(ceil(conf*n)-1, 0, n-1)` (RESEARCH P6).

### `evaluation/{protocol,run_manifest,test_lock}.py` (N, 05-04)

Analog: `models/checkpoint.py` `save_checkpoint`/`read_contract` (`:220-260`): schema/version string constant, `_sha256(path)` helper, tmp + `os.replace` atomic publish, `json.dumps(..., sort_keys=True)`; stdlib-only, no `wsi_ai.imaging` import. Locks and manifests written as bytes (Pattern 2). Lock key = `test_set_sha256`.

### `trainer.py` (M, 05-03)

Analog: itself. Add scheduler after `evaluate_bags` (`:142`), history keys (`:143-151`), logits in `evaluate_bags` preds (`:214-222`):

```python
val_metrics, val_preds, val_loss = evaluate_bags(model, val_ds, dev, class_names, criterion)
record = {"epoch": epoch, "train_loss": float(np.mean(losses)), ..., "val_macro_auroc": ...}  # + lr, epoch_seconds, load_seconds
```
Per-bag step (`:131-140`) is the `grad_accum_bags == 1` path to keep exact. Model creation `:111` (`ABMIL(model_config).to(dev)`) becomes `build_model(architecture, model_config.to_dict())`. Step `ReduceLROnPlateau` on finite val loss only (RESEARCH Pattern 1); do not pass `verbose`.

### `training/runner.py` (N, 05-03)

Analog: `experiments/train_mil.py` body (`:90-250`): task/dataset load, split, encoder spec + weights sha (`:111-125`), `resolve_bags`, `train_mil`, `save_checkpoint`. Extract, do not re-write. `TrainingContext` is `@dataclass(frozen=True)` with mapping defaults via `default_factory`; subclasses must also be frozen (RESEARCH Pattern 3).

### `experiments/train_mil.py` (M, 05-03)

Analog: itself. Failures are `raise SystemExit("msg")` (exit 1); convert each to explicit `print` + `return N` per the 2/3/4/5/6 table (RESEARCH P9). Run dir (`:98-100`):

```python
stamp = time.strftime("%Y%m%d-%H%M%S")
run_dir = _resolve(base, cfg["output_dir"]) / f"{cfg['run_name']}-{stamp}"
run_dir.mkdir(parents=True, exist_ok=False)     # FileExistsError -> exit 3
```
Tests must vary `run_name` between back-to-back runs (P10). Exit-6 message: count only plus "no compatible feature cache" substring (SF-6).

### Configs (`train_paper_defaults.yaml`, `eval_protocol.yaml`)

Analog: `experiments/configs/train_abmil.yaml` and `task_template.yaml` (commented YAML templates loaded with `yaml.safe_load`).

### Tests and conftests

- `src/ai/tests/conftest.py` (`from __future__ import annotations`, module docstring stating fixtures are SYNTHETIC, `REPO_ROOT = Path(__file__).resolve().parents[3]`). Add autouse `_isolate_wsi_env` with `monkeypatch.setenv`/`tmp_path`.
- `src/backend/tests/conftest.py`: `settings` fixture passes tmp dirs explicitly; add the same autouse fixture.
- `experiments/tests/conftest.py`: Phase 4 plan 04-01 creates it (RESEARCH SF-7); 05-04 must Read and extend in place. `test_experiment_scripts.py:60-100` `synthetic_experiment` builds config with `output_dir: runs` under `tmp_path`, so `WSI_EXPERIMENTS_RUNS_DIR=<tmp_path>` keeps it allowed.
- Tolerant-construction regression: `test_abmil_and_checkpoint.make_contract` builds `CheckpointContract(**base)` without `format_version`.

## Shared Patterns

### Torch-free modules / lazy imports
**Source:** `models/checkpoint.py:267-270`, `workers/analysis_worker.py:137-146`, `runtime/device.py`.
**Apply to:** `paths`, `filelock`, `gpu_lease`, `evaluation/*`, `tasks/*`, `factory`. Import torch/scipy inside functions; add a subprocess test asserting `numpy`/`torch` not in `sys.modules` for stdlib modules.

### Accumulated validation errors
**Source:** `tasks/labels.py:112-200`. Collect `errors: list[str]` with `where = f"line {n}"`, raise one error type with the list.
**Apply to:** `site_id`/`fold` validation, `CVConfig` validation.

### Typed error to stable code mapping
**Source:** `workers/analysis_worker.py:136-176` ordered table. **Apply to:** `GpuBusyError`, `PathConfigError`.

### Atomic canonical JSON writes
**Source:** `models/checkpoint.py` `save_checkpoint` (`:235-260`); `json.dumps(..., sort_keys=True)`. **Apply to:** `cv_split.json`, lock files, `run_manifest.json`. Write bytes, newline-terminated, tmp + `os.replace`.

### No absolute paths / raw patient ids in outputs
**Source:** D-02/D-07/D-09. Fix at `train_mil.py:219` (absolute `dataset_manifest` in report) and `labels.py:195` (raw ids in warning).

### Pin before edit
**Source:** RESEARCH.md. Write `test_make_split_assignments_pinned`, the single-part bag byte-identity test and the 1.0-serialisation test before touching `splits.py`, `bag_dataset.py`, `checkpoint.py`.

## No Analog Found

| File | Role | Data Flow | Reason |
|---|---|---|---|
| `src/ai/tests/fake_ollama.py` | test helper | request-response | No HTTP fake server exists; use stdlib `ThreadingHTTPServer` per D-04 |
| `runtime/gpu_lease.py` (HTTP + `/proc` start-ticks parts) | service | event-driven | No existing lease or Ollama client; `_FileLock` covers only flock |
| `evaluation/stats.py` (cluster bootstrap, permutation, Holm, McNemar) | utility | transform | Only `metrics.py` exists; follow RESEARCH Code Examples 3-5 and hand-value tests |
| `tasks/splits.py` site greedy assignment | service | batch | No site-level assignment exists; apply RESEARCH SF-1 (total-deviation objective) |
| `experiments/benchmarks/gpu_lease_live_check.py` closed-schema JSON | CLI | event-driven | Only generic benchmark CLIs; follow D-47 and R-43 |

## Spec Findings the planner must apply (from RESEARCH)

SF-1 site-greedy objective (use total deviation over all folds); SF-2 strict tolerance (`> tol + 1e-12`); SF-3 template mapping test lives in 05-03; SF-4 parity "accepted lock set" is empty for relative; SF-5 pin `PreprocessingConfig` fields via a named constant (Phase 8 extends); SF-6 exit-6 message without slide ids; SF-7 conftest ownership; P3 `default_factory` for mapping defaults.

## Metadata

**Analog search scope:** `src/ai/wsi_ai/{tasks,models,training,inference,runtime,evaluation,workers,features}`, `src/ai/tests`, `src/backend/tests`, `experiments/`
**Files scanned:** ~25 read (targeted ranges), tracked-file list checked
**Pattern extraction date:** 2026-10-06
