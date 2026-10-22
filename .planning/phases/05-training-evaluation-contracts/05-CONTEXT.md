# Phase 5: Training & evaluation contracts - Context

**Gathered:** 2026-09-29 (reconciled 2026-09-29)
**Status:** Ready for planning
**Milestone:** v1.0 ClinicGraphRAG-WSI · **Requirements:** CV-01, CV-02, CV-03, CTR-01, CTR-02, CTR-03, CTR-04, TRN-01, EVL-01, EVL-02, EVL-03, RUN-01 · **Honesty target:** every requirement IMPLEMENTED + SYNTHETIC-TESTED (EVL-03: IMPLEMENTED). RUN-01 is also REAL-VERIFIED by one live run with a loaded Ollama model on this machine. Nothing produced here is a performance number. · **Depends on:** Phase 4 — 04-01 (`data/*` ignore rule, `src/backend/tests/test_repo_hygiene.py`), 04-02 (extraction-ID invariance that the CTR-03 pins re-assert) and 04-03 (a pulled Ollama model, needed only for the RUN-01 live check). Consumed by Phases 6, 7, 8, 9, 10, 12, 13, 14, 16 and 17.

<domain>
## Phase Boundary

**Delivers** every data-independent contract that real training and evaluation need, each proven on
synthetic fixtures (ROADMAP §Phase 5; R-02, R-06..R-08, R-10, R-11, R-25..R-27, R-36, R-37, and the
2026-09-29 reconciliation R-41..R-43, in which Phase 5's training/evaluation contracts are authoritative):

1. **Paths and test isolation (R-25, R-42).** Torch-free `wsi_ai/runtime/paths.py`, created **only** by
   05-04, plus autouse isolation in the three pytest suites.
2. **Labels and CV (CV-01..03, R-27).**
   - First-class `site_id`/`fold` columns and `GroupingStrategy.SITE`.
   - `TaskConfig.to_dict()` emits `extra`; `patient_key()`.
   - `CVConfig`/`make_cv_split`/`site_preserved_kfold`, and a canonical `cv_split.json` (`cv-split/1.0`).
3. **Contracts (CTR-01..04).**
   - Checkpoint format 1.1 (`encoders[]`, `calibration`, `training.cv`), readable alongside 1.0.
   - The `wsi_ai.models.build_model` factory.
   - Multi-part bags grouped by extraction, `check_features_compatibility` and `bag_feature_key`.
   - Regression pins.
4. **Trainer (TRN-01).**
   - ReduceLROnPlateau, val-loss selection, `grad_accum_bags`, factory-built models and logits in
     predictions.
   - `train_paper_defaults.yaml`.
   - The `run_training()` seam in `wsi_ai/training/runner.py`, with `train_mil.py` on top of it.
5. **Evaluation library (EVL-01..03, R-36).**
   - Metrics, calibration, uncertainty and statistics: the single implementation later phases delegate
     to.
   - The `run_manifest.json` writer, the held-out test lock and the `eval_protocol.yaml` template.
6. **GPU arbitration primitive (RUN-01).**
   - `GpuLease`, `read_holder`, `unload_ollama_models`, `check_cuda_headroom` and the post-init check.
   - Wiring into the two existing GPU worker job kinds and the three GPU experiments CLIs.
   - One live verification.

**Explicitly NOT in this phase:**

| Item | Owner |
|---|---|
| Cohort, label CSV, institution normalisation, CSV fold assignment, `wsi_ai.privacy` (R-28), TCGA acknowledgement constant | Phase 6 |
| `run_cv.py`, `freeze_cv_split.py`, pilot G, OOF export, calibration/bias runs, protocol freeze and amendments (`check_amendment`, `record_pilot_g`), refit, `model_card.py`, calibrated `result.json` fields, `model_confidence()` (R-30) | Phase 7 |
| ConvNeXtV2/Swin specs, timm, `extract_features_multi`, `encoder_ids` in jobs/API, the API-side multi-encoder 422 guard | Phase 8 |
| `dual_path_abmil` and its contract rules, the multi-encoder inference path, `class_contribution`, the single `INFERENCE_PIPELINE_VERSION` bump, `run_ablation.py`, `stats_compare.py` | Phase 9 |
| Heatmap, attention checks | Phase 10 |
| Job lanes, `priority` migration, cooperative yield (`PriorityYielder`), LLM job kinds holding the lease, the `sys.modules` torch guard, assistant settings, the R-40 backend data-dir guard | Phase 14 |
| `ollama` pytest marker (R-33) | Phases 13/14 |
| `evaluate_test.py`, the single real test unlock, BCa intervals | Phase 16 |
| RAG group aggregation in `rag_stats`, RAG protocol and its lock usage | Phase 17 |
| Any real-data training, download or performance number | Phases 6–9, 16 |

</domain>

<decisions>
## Implementation Decisions

### A. Path resolution and test isolation (R-25)
- **D-01:** `src/ai/wsi_ai/runtime/paths.py` (stdlib only; importable by the API):
  ```python
  class PathConfigError(ValueError); class RunDirError(PathConfigError); class PathLeakError(ValueError)
  def repo_root() -> Path            # $WSI_REPO_ROOT, else Path(__file__).resolve().parents[4]; must contain src/ai/wsi_ai and experiments/
  def data_root() -> Path            # <repo>/data (not overridable: backend WSI_DATA_DIR means the raw-slide dir)
  def raw_data_dir() -> Path         # $WSI_DATA_DIR             or <repo>/data/raw
  def processed_dir() -> Path        # $WSI_PROCESSED_DIR        or <repo>/data/processed
  def models_dir() -> Path           # $WSI_MODELS_DIR           or <repo>/data/models/checkpoints
  def encoder_weights_dir() -> Path  # $WSI_ENCODER_WEIGHTS_DIR  or <repo>/data/models/encoders
  def jobs_dir() -> Path             # $WSI_JOBS_DIR             or <repo>/data/jobs
  def gpu_lock_path(jobs_dir: Path | None = None) -> Path    # <jobs_dir>/gpu.lock; an explicit argument must be absolute
  def eval_locks_dir() -> Path       # $WSI_EVAL_LOCKS_DIR       or <repo>/data/eval_locks
  def splits_dir() -> Path           # $WSI_SPLITS_DIR           or <repo>/data/splits (Phase 7 cv_split_v1 / cohort_extractions_v1 live in <splits_dir>/<task_id>/)
  def experiments_runs_dir() -> Path # $WSI_EXPERIMENTS_RUNS_DIR or <repo>/experiments/runs
  def experiments_dir() / experiments_configs_dir() / eval_protocol_path() -> Path
  def assert_run_dir_allowed(path: Path) -> Path   # resolved path strictly inside experiments_runs_dir(), else RunDirError
  def resolve_run_dir(ref: str | Path, *, must_exist: bool = True) -> Path
      # the run-dir resolver Phases 7/9/16 asked for: a run id (^[A-Za-z0-9][A-Za-z0-9_.\-]{0,127}$) → experiments_runs_dir()/ref;
      # a path → resolved (relative against repo_root(), symlinks followed); the result must be a DIRECT child of
      # experiments_runs_dir(), else RunDirError. Nested outputs (e.g. Phase 9 `refit/<V>`) use assert_run_dir_allowed.
  def relative_to_repo(path: Path) -> str          # posix relpath; "$WSI_<VAR>/<rel>" for env-rooted dirs; else basename
  def is_absolute_path_string(s: str) -> bool      # POSIX "/", "~/", "C:\" or "C:/", UNC "\\"
  def assert_no_absolute_paths(obj, *, where: str) -> None   # recursive over dict/list/str; PathLeakError
  def resolved_paths_summary(**paths: Path) -> dict[str, str] # absolute strings, for CLI stdout summaries only
  ```
  - Env names equal the backend `Settings` names (`env_prefix="WSI_"`, `app/core/config.py:22-27`), so
    both sides read the same variables.
  - Env values pass through `expanduser()` and must then be absolute. A relative value raises
    `PathConfigError`, so nothing is ever CWD-relative. Unset variables fall back to the repo-root default.
    This one policy covers **every** `WSI_*` directory value read by `wsi_ai`, including the later
    knowledge, retrieval, generation and evaluation settings (R-42). CLI *arguments* (not env values) may
    still be relative; they resolve against `repo_root()`.
  - Backend `Settings` are unchanged; their CWD-relative defaults (`config.py:30-33,53-57`) keep their
    meaning (R-42 compatibility). New backend path settings (Phase 14: knowledge, indexes, assistant,
    audit) take their defaults from these helpers and reject relative env values. The backend passes
    absolute paths to workers (`--db`), and D-49 closes the one remaining divergence.
  - **Ownership (R-42, resolved 2026-09-29).** `paths.py` is created **only** by 05-04; no other plan
    creates, forks or rewrites it, and Phases 6, 7, 8, 9, 11, 12, 14, 16 and 17 depend on 05-04 for it.
    Phase 11 (11-01, `depends_on: 05-04`) **extends** it after 05-04 with `knowledge_dir()`,
    `knowledge_data_dir()` and `rag_indexes_dir()` under the same absolute-only policy, without changing
    any function listed here. `splits_dir()` and `resolve_run_dir()` above are the helpers Phases 7, 9 and
    16 asked for, so none of them edits `paths.py`. Wherever another context says `data_dir()`, it means
    `data_root()` here (the raw-slide dir is `raw_data_dir()`, backend `WSI_DATA_DIR`).
  - `python -m wsi_ai.runtime.paths --json` prints `resolved_paths_summary(...)` for every helper plus
    `gpu_lock`, or exits 2 with the `PathConfigError` message (no traceback); D-03 uses it as the CLI
    probe.
- **D-02:** Uses in this phase.
  - `GpuLease` default path.
  - Worker lock `gpu_lock_path(Path(args.db).resolve().parent)`. The backend passes an absolute DB
    path (`app/main.py:63-66`, `job_service.py:168`), so production resolves to `<repo>/data/jobs/gpu.lock`.
  - Test-lock root, the run manifest (repo-relative paths only), and `train_mil.py` run dirs
    (`assert_run_dir_allowed`, else exit 2).
  - The `benchmark_feature_extraction.py --output` default, which becomes
    `repo_root()/perf_results/phase3_feature_extraction.json` (today CWD-relative, `:99`).
  - CLIs print `resolved_paths_summary(...)` in their stdout summary JSON. No absolute path is written
    to `run_manifest.json`, `report.json`, `cv_split.json`, checkpoints, lock files or benchmark JSON.
- **D-03:** Parity test (R-25, R-42) `src/backend/tests/test_paths_parity.py`, a table-driven matrix
  `PATH_CONSUMERS × VALUE_KINDS × CWDS` (≥ 18 parametrised cases):
  - **Consumers.** Backend `Settings(_env_file=None)` (existing fields); the CLI probe
    `python -m wsi_ai.runtime.paths --json` (subprocess); the worker lock rule
    `gpu_lock_path(Path(db).resolve().parent)` with the D-49 guard. Phase 11 appends a `KnowledgeSettings`
    row and Phase 12 a `RetrievalSettings` row to the same `PATH_CONSUMERS` table (they extend this file,
    never fork it); their rows assert the same accept/refuse policy for their own dir variables.
  - **Values** of `WSI_JOBS_DIR` (and each row's own dir variables): unset · absolute tmp · relative
    `rel/jobs`. **CWDs:** `src/backend` and a tmp dir outside the repo (`monkeypatch.chdir`, and `cwd=` for
    subprocesses).
  - **Expected policy (one table, asserted cell by cell):**
    - unset → every `wsi_ai` consumer gives `<repo>/data/jobs/gpu.lock` from both CWDs; the backend equals
      it from `src/backend` (its documented launch CWD);
    - absolute → every consumer, backend included, gives `<tmp>/gpu.lock` from both CWDs;
    - relative → every `wsi_ai` consumer refuses (`PathConfigError`; CLI exit 2, message without a
      traceback) from both CWDs. The backend's existing fields still accept it CWD-relative (R-42
      compatibility), but any job it launches is refused by the D-49 guard;
    - backend with the variable unset, launched from the tmp CWD → resolves outside the repo → the D-49
      guard refuses the job (`path_config`).
  - **Final assertion:** for each value kind, the set of `gpu.lock` paths that any *accepted* cell can
    acquire has exactly one element. The processed, models and encoders dirs are compared the same way
    for the backend-vs-helper pairs.
- **D-04:** Test isolation.
  - An autouse fixture `_isolate_wsi_env` goes into `src/ai/tests/conftest.py`,
    `src/backend/tests/conftest.py` and a new `experiments/tests/conftest.py` (modified if Phase 4 created
    one). Per test it sets:
    - `WSI_OLLAMA_HOST=http://127.0.0.1:9` (a closed port, so unload is "unreachable → skip");
    - `WSI_JOBS_DIR=<tmp>/jobs`, `WSI_EVAL_LOCKS_DIR=<tmp>/eval_locks` and `WSI_SPLITS_DIR=<tmp>/splits`;
    - `WSI_EXPERIMENTS_RUNS_DIR=<tmp>`. In experiments this is `tmp_path` itself, so `output_dir: runs`
      (`test_experiment_scripts.py:78`) stays allowed.
  - 05-04 creates `experiments/tests/conftest.py`; later phases (07-01: `WSI_PROCESSED_DIR`,
    `WSI_MODELS_DIR`) **extend** `_isolate_wsi_env` in place and never re-create the file.
  - Subprocess CLIs inherit these. No test touches the real `data/jobs/gpu.lock*`, `data/eval_locks/`
    or a running Ollama. This resolves 08-REVIEW's isolation issue before Phase 14 D-17.
  - As a defensive measure, the Playwright backend env (`src/frontend/tests/browser/global.setup.ts:47-54`,
    which already sets a tmp `WSI_JOBS_DIR`) also gets `WSI_OLLAMA_HOST=http://127.0.0.1:9`. No AI job
    runs there today.
  - `src/ai/tests/fake_ollama.py` is created here and extended by Phase 14:
    - a stdlib `ThreadingHTTPServer` on 127.0.0.1:0 serving `GET /api/version|tags|ps`;
    - `POST /api/generate`, where `keep_alive: 0` removes the model after `unload_delay_s`;
    - request recording and an `ignore_unload` mode.
- **D-49:** Worker jobs-dir guard (R-42 parity; added 2026-09-29). In `analysis_worker.main()`, inside
  the existing `try` (`:193-206`) and before `gpu_session` (D-45), so the refusal is recorded like any
  other failure:
  - `jobs_dir()` is called first, so a relative `WSI_JOBS_DIR` in the worker's environment raises
    `PathConfigError`.
  - If `WSI_JOBS_DIR` is **unset**, `Path(args.db).resolve().parent` must equal `jobs_dir()` (the repo
    default). Otherwise the worker refuses. This catches a backend started from another CWD, or one that
    reads `WSI_JOBS_DIR` only from its `.env` file (CLIs never read `.env`), either of which would give a
    second `gpu.lock`.
  - If it is set (absolute), the D-02 rule applies unchanged (lock next to the DB), so tmp-DB tests and
    the D-47 scenario A keep working. Every suite sets it through D-04.
  - A refusal fails the claimed job with the error code `path_config`: `classify_error` maps
    `PathConfigError` → `path_config`, right after the `gpu_busy` row. The message is user-safe, contains
    no path, and says "start the backend from src/backend or export an absolute WSI_JOBS_DIR". The worker
    returns 1, as it does for any recorded failure, and no GPU work starts.
  - Backend `Settings` are not modified (R-42).

### B. Labels, sites, patient key, task extra (CV-02, R-27)
- **D-05:** `LabeledSample` gains `site_id: str | None = None` and `fold: int | None = None`, after `extra`.
  - The known columns (`labels.py:128`) become `slide_id, slide_ref, class_label, patient_id, split,
    site_id, fold`. So `site_id` and `fold` leave `extra`, as `split` does. Other fold columns
    (`fold_r1`, …) stay in `extra` as strings.
  - `SITE_ID_PATTERN = ^[A-Za-z0-9][A-Za-z0-9_.\-]{0,63}$`; Phase 6 slugs are a subset. `fold` is an
    int in 0..99 and is empty on `split == test` rows.
  - These are `LabelValidationError`s:
    - an invalid `site_id`;
    - a non-integer or out-of-range `fold`, or a fold on a test row;
    - a patient with more than one `site_id` ("one site per patient") or more than one `fold`;
    - `grouping: site` without a `site_id` column, with an empty value, or without `patient_id`.
- **D-06:** `GroupingStrategy.SITE = "site"` (`task_config.py:41-46`).
  - `LabeledDataset.group_id()` (`labels.py:67-72`) returns `site_id` for SITE.
  - A new `patient_group_id(sample)` returns `patient_id`, or `slide_id` under documented
    `grouping: slide`. Every leakage check uses it, so the patient-level assertion always runs.
  - `summary()` adds `num_patients` and `num_sites`.
- **D-07:** `patient_key(task_id: str, patient_id: str) -> str` (torch-free, `wsi_ai/tasks/labels.py`).
  - Formula: `"pat_" + sha256(f"{task_id}|{patient_id}".encode("utf-8")).hexdigest()[:16]`, with
    `PATIENT_KEY_PATTERN = ^pat_[0-9a-f]{16}$`.
  - `task_id` must match `TASK_ID_PATTERN` (`task_config.py:29`) and `patient_id` must be non-empty,
    else `ValueError`. `LabeledDataset.patient_key(sample)` is added.
  - Pin: `patient_key("tcga_nsclc_luad_lusc", "TCGA-91-A4BD") == "pat_bcd9635319a29fa3"`.
  - No Phase 5 output holds a raw patient id:
    - the label-conflict warning (`labels.py:195`) lists patient keys. Today it lists raw ids that reach
      `report.json` and `checkpoint.json` through `dataset.summary()`;
    - every `PatientLeakageError` message lists patient keys;
    - `cv_split.json` holds counts only.
- **D-08:** `TaskConfig.to_dict()` (`task_config.py:79-92`) adds `"extra": <deep copy>`.
  - The copy is JSON-safe: `date`/`datetime` → ISO string, tuple → list, any other non-JSON value →
    `TaskConfigError`.
  - `from_dict` accepts a nested `extra` mapping, merges it with unknown top-level keys, and rejects a key
    that appears in both. `from_dict(to_dict(t)) == t`.
- **D-09:** `public_task_dict(task) -> dict` (torch-free, `task_config.py`).
  - It is `to_dict()` with `dataset_manifest` reduced to its basename. Inside `extra`, recursively, every
    string (or list of strings) under a key ending `_manifest`, `_path`, `_dir`, `_file` or `_csv` is
    reduced to its basename too.
  - `run_training` writes it into `checkpoint.json` and `report.json`, so label provenance reaches both
    without paths. This fixes `train_mil.py:219`, which writes an absolute `dataset_manifest` into
    `report.json`, and extends `:190`.

### C. Cross-validation (CV-01, CV-03)
- **D-10:** `CVConfig` in `wsi_ai/tasks/splits.py` (torch-free; NumPy RNG only; no scikit-learn):
  ```python
  @dataclass(frozen=True)
  class CVConfig:
      n_folds: int = 5
      n_repeats: int = 3
      grouping: str = "patient"                           # "patient" | "site"
      test_strategy: str = "predefined"                   # "predefined" (split == "test") | "stratified_group" | "none"
      test_fraction: float = 0.2                          # stratified_group only
      fold_columns: tuple[str | None, ...] | None = None  # per repeat: column name → read folds; None → seeded assignment
      inner_val_fraction: float = 0.15                    # inner patient-grouped early-stopping split
      seed: int = 1337                                    # repeat seed = seed+r; unit seed = seed+100*r+k; refit seed = seed
      on_missing_class: str = "fail"                      # "fail" | "warn"
      fold_class_balance_tolerance: int | None = None     # max |n_c - n_c'| within a val fold
      fold_size_tolerance: float | None = None            # max |size - mean| / mean over val folds
      def to_dict(self) -> dict; @classmethod def from_dict(cls, d) -> "CVConfig"
      @classmethod def from_protocol_cv(cls, cv_block: Mapping, *, sensitivity: bool = False) -> "CVConfig"   # D-36/D-37 keys
  ```
  - Validation raises `CVSplitError(SplitError)` unless: `n_folds >= 2`, `n_repeats >= 1`,
    `0 < inner_val_fraction <= 0.5`, `0 < test_fraction < 0.5`, the `fold_columns` length equals
    `n_repeats` (when not `None`; `None` = seeded assignment for every repeat), and `grouping=site` has a
    `site_id` for every sample.
  - The seeds reproduce Phase 6 (repeats 1–2 = 1338/1339) and Phase 7 D-11 (`1337+100*r+k`).
  - There are no `strategy`, `fold_column` or `inner_fraction` fields. The dataclass constructor raises
    `TypeError` for them, and `from_dict` raises `CVSplitError` naming the canonical field
    (`fold_columns`, `inner_val_fraction`), so a consumer using the old names fails loudly.
  - **The two protocol configs (R-41), module constants in `splits.py`:**
    ```python
    SITE_CV_5X3 = CVConfig(grouping="site", n_folds=5, n_repeats=3, fold_columns=("fold", None, None),
                           inner_val_fraction=0.15, seed=1337, fold_class_balance_tolerance=2, fold_size_tolerance=0.25)
    PATIENT_SENSITIVITY_CV_5X3 = dataclasses.replace(SITE_CV_5X3, grouping="patient", test_strategy="predefined",
                                                     fold_columns=None)
    ```
    - Phases 7, 9 and 16 derive **everything** from one call,
      `make_cv_split(full_dataset, SITE_CV_5X3)`: the 15 outer folds, their inner splits, the refit split
      and the test set. `full_dataset` includes the `split == "test"` rows, because
      `test_strategy="predefined"` takes the test set from them. Writing the R-41 literal in place of the
      constant is equivalent (tested). Nobody calls `make_cv_split` once per repeat.
    - The patient-grouped sensitivity split (Phase 9, FUS-05) is the second, **explicit** config. It uses
      the same test ids (same `test_set_sha256`), n_folds, n_repeats, seed, `inner_val_fraction` and
      tolerances. `fold_columns=None` is deliberate: Phase 6's `fold` column is site-preserved by
      construction, so reading it would make sensitivity repeat 0 site-grouped. Every sensitivity repeat is
      therefore a seeded patient assignment (seeds 1337/1338/1339).
- **D-11:** `make_cv_split(dataset, config) -> CrossValidationSplit`:
  1. **Test set.**
     - `predefined` = the rows with `split == "test"`; none → `CVSplitError`.
     - `stratified_group` = a seeded carve-out of whole groups at the CV grouping level, per class,
       with `_stratified_group_split` semantics (`splits.py:140-196`).
     - `none` = empty, with a warning.
  2. **Dev groups** are sites under `grouping=site`, patients otherwise.
  3. **Folds for repeat r.**
     - If `fold_columns[r]` is set, the folds come from
       `site_preserved_kfold(dataset, fold_column=fold_columns[r])`.
     - Otherwise folds are assigned with seed `seed + r`.
       - Patients: dealt round-robin per majority class from a seeded permutation. The pointer carries
         across classes, so fold totals balance.
       - Sites: ordered by (−size, seeded rank). Each site goes to the fold that minimises
         `Σ_c (n_fc + s_c − N_c/K)²`; ties go to the smaller fold, then the lower index. With within-site
         class balance (R-09) these folds are class-balanced by construction.
  4. **Per fold k.**
     - `val` = fold k; outer train = every other dev slide.
     - The inner split is a patient-grouped, stratified holdout of the outer train: fraction
       `inner_val_fraction`, seed `seed+100r+k`. A class with ≥ 3 patients gets ≥ 1 inner patient;
       otherwise a warning is recorded.
  5. **Refit split:** the same holdout over all dev slides, with seed `seed`.
  6. **Checks:** D-14 leakage, D-15 class coverage and tolerances.
- **D-12:** Types:
  ```python
  @dataclass(frozen=True) class OuterFold: fold: int; train: tuple[str, ...]; val: tuple[str, ...]
  @dataclass(frozen=True) class CVFold: repeat: int; fold: int; unit_seed: int; fold_source: str   # "column:<name>" | "assigned"
                                        train: tuple[str, ...]; inner_val: tuple[str, ...]; val: tuple[str, ...]
  @dataclass(frozen=True) class RefitSplit: seed: int; train: tuple[str, ...]; inner_val: tuple[str, ...]
  @dataclass class CrossValidationSplit:
      task_id: str; dataset_sha256: str; config: CVConfig; test: tuple[str, ...]
      folds: tuple[CVFold, ...]            # ordered (repeat, fold)
      refit: RefitSplit; warnings: list[str]
      extra: Mapping[str, Any] = MappingProxyType({})   # filled by load_cv_split from the file's `extra` (D-16)
      def repeat(self, r) -> list[CVFold]; def fold(self, r, k) -> CVFold; @property def test_set_sha256(self) -> str
      def to_dict(self, dataset, *, extra: Mapping | None = None) -> dict; def describe(self, dataset) -> dict
  def site_preserved_kfold(dataset, *, fold_column: str = "fold", n_folds: int | None = None) -> list[OuterFold]
  def assert_partitions_disjoint(partitions: Mapping[str, Sequence[str]], dataset, *, check_sites: bool) -> None
  def assert_cv_leakage_free(split: CrossValidationSplit, dataset) -> None
  def test_set_sha256(slide_ids: Iterable[str]) -> str    # sha256("\n".join(sorted(ids)).encode()); also the test-lock key (D-39)
  def cv_split_canonical_bytes(split, dataset, *, extra=None) -> bytes   # the D-16 bytes; write_cv_split writes exactly these
  def write_cv_split(path, split, dataset, *, extra=None, overwrite=False, sha256_sidecar=True) -> str
  def load_cv_split(path, dataset) -> CrossValidationSplit
  ```
  - `CrossValidationSplit.test_set_sha256` = `test_set_sha256(split.test)` = the file's
    `test.slide_ids_sha256`. It is the only held-out identity (the D-39 lock key). The file sha
    (`cv_split_sha256`) is provenance only.
  - `write_cv_split` / `load_cv_split` / `cv_split_canonical_bytes` are the **only** reader, writer and
    serialiser of `cv-split/1.0` (R-41). Consumer freeze/verify steps compare against
    `cv_split_canonical_bytes` and never call `json.dumps` on a split themselves.
  - `test_set_sha256.__test__ = False`. Without it, pytest would collect the function as a test whenever
    it is imported into a test module (it matches `test_*`). The same guard applies to the D-39 classes.
- **D-13:** `site_preserved_kfold` (CV-03).
  - It reads the first-class `fold`, or `extra[fold_column]`, for every non-test row.
  - Every dev row needs an int in `0..K-1`, where K = `n_folds` or max+1, and no fold may be empty.
  - Every row needs a `site_id`. A site in two folds, or a patient in two folds, raises `CVSplitError`
    naming the site or patient key.
  - It returns K `OuterFold`s (DATASET §3.4).
- **D-14:** Leakage assertions (always run).
  - For every (r, k): slide- and patient-level disjointness of {train, inner_val, val, test}.
  - Under `grouping=site`, also site-level disjointness of {train ∪ inner_val, val, test}. The inner
    split is patient-grouped, so one site may appear in both train and inner_val.
  - `inner_val ⊂ outer train`; every dev slide is `val` exactly once per repeat; the refit sets are
    disjoint from the test set at patient level, and at site level under site grouping.
  - `assert_no_group_leakage` (`splits.py:104-120`) keeps its signature, delegates to
    `assert_partitions_disjoint`, and adds the patient-level check for non-patient grouping.
  - The single-split `make_split` assignments are unchanged; a pinned test is written before any refactor.
- **D-15:** Class coverage and tolerances.
  - Every val fold and every train set must hold every class present in the dev set.
  - With `on_missing_class="fail"` a violation raises `CVSplitError` listing per-fold class counts. With
    `"warn"` it adds a warning to `split.warnings` (success criterion 1).
  - A class missing only from an inner split is always just a warning.
  - A tolerance violation raises `CVSplitError`. Phase 7 sets the tolerances to 2 and 0.25.
- **D-16:** `cv_split.json` (`cv-split/1.0`).
  - Canonical bytes: `json.dumps(d, indent=2, sort_keys=True, ensure_ascii=True) + "\n"`.
  - It holds **no timestamps**, so `--verify` can byte-compare (07-REVIEW), and **no raw patient ids**:
    only `patient_keys` (R-27).
  - It does list the test slide ids, which Phase 16 D-03 reads. The file is therefore never copied into a
    training run dir: run manifests record its repo-relative path and sha256 (07 D-03e).
  ```json
  {"schema": "cv-split/1.0", "task_id": "…", "dataset_sha256": "<64 hex>", "config": {"…": "CVConfig.to_dict()"},
   "grouping": "site", "n_folds": 5, "n_repeats": 3,
   "test": {"strategy": "predefined", "slide_ids": ["…"], "patient_keys": ["pat_…"], "n_slides": 30, "n_patients": 30,
            "site_ids": ["…"], "class_counts": {"LUAD": 15, "LUSC": 15}, "slide_ids_sha256": "<test_set_sha256>"},
   "repeats": [{"repeat": 0, "seed": 1337, "fold_source": "column:fold",
                "folds": [{"fold": 0, "unit_seed": 1337, "train_slide_ids": [], "inner_val_slide_ids": [],
                           "val_slide_ids": [], "val_site_ids": [],
                           "class_counts": {"train": {}, "inner_val": {}, "val": {}},
                           "n_patients": {"train": 0, "inner_val": 0, "val": 0}}]}],
   "refit": {"seed": 1337, "train_slide_ids": [], "inner_val_slide_ids": [], "class_counts": {}},
   "warnings": [], "extra": {}}
  ```
  - `write_cv_split`:
    - writes atomically (tmp + `os.replace`) and writes a `<path>.sha256` sidecar;
    - refuses to overwrite (`FileExistsError`) unless `overwrite=True`;
    - returns the file sha256;
    - raises `CVSplitError` if a raw `patient_id` of the dataset occurs anywhere in the bytes, including a
      caller's `extra` (for example Phase 7's `cohort_id` or extraction map).
  - **Extensions go through the owner schema.** A consumer's extra fields live under the top-level
    `extra` object, never as new top-level keys. For Phase 7 these are `cohort_id`, `label_csv_sha256`,
    `eval_protocol_sha256`, `cohort_extractions_sha256`, `repeat_index_base: 0` and
    `extraction_ids{slide_id: ext_…}`. `extra` must be JSON-safe; it is sorted by the canonical dump and
    returned unchanged by `load_cv_split` (`split.extra`, a read-only mapping).
  - `load_cv_split` checks the schema and `dataset_sha256`, recomputes the test ids (from the split
    column, or by re-running the seeded carve-out), checks them against `test.slide_ids` and
    `slide_ids_sha256`, then re-runs D-14.

### D. Checkpoint contract 1.1 and factory (CTR-01, R-07)
- **D-17:** Constants (`models/checkpoint.py`, torch-free).
  - `CHECKPOINT_FORMAT_VERSION = "1.1"` (the writer's version); `SUPPORTED_FORMAT_VERSIONS = ("1.0", "1.1")`.
  - `FEATURE_COMPOSITION = "concat_in_encoder_order"`.
  - `ENCODER_IDENTITY_KEYS = ("encoder_id", "encoder_version", "encoder_weights_sha256", "preprocessing_fingerprint")`
    and `ENCODER_ENTRY_KEYS = ("role", *ENCODER_IDENTITY_KEYS, "embedding_dim", "license")`.
  - `ENCODER_ROLE_PATTERN = ^[a-z][a-z0-9_]{0,31}$`, `DEFAULT_ENCODER_ROLE = "primary"`,
    `CALIBRATION_METHODS = ("temperature",)`.
  - `SUPPORTED_ARCHITECTURES` stays `("abmil",)`; Phase 9 appends `dual_path_abmil`.
- **D-18:** `CheckpointContract` (`checkpoint.py:64-83`) gains, after `extra`:
  `encoders: list[dict] | None = None`, `feature_composition: str | None = None` and
  `calibration: dict | None = None`.
  - **Normalisation.** `__post_init__` turns `encoders=None` into
    `[{"role": "primary", <4 identity keys from encoder>, "embedding_dim": embedding_dim, "license": <spec licence or None>}]`,
    using a torch-free `ENCODER_SPECS` lookup, and sets `feature_composition` for 1.1. Consumers always
    read `contract.encoders` (Phase 9 D-19).
  - **Serialisation.** `to_dict()` for format "1.0" writes exactly the Phase 3 key set, with no
    `encoders`/`feature_composition`/`calibration`. Format "1.1" includes them. `from_dict` rejects
    `encoders` or `calibration` in a 1.0 file.
  - **`validate()`** (`:118-147`). For both formats, the version must be in `SUPPORTED_FORMAT_VERSIONS`
    (message unchanged). For 1.1 only:
    - `encoders` is non-empty; each entry has `ENCODER_ENTRY_KEYS`, non-empty identity strings, an int
      `embedding_dim >= 1`, a unique role matching the pattern, and a `license` that is a str or null;
    - `sum(dims) == embedding_dim == model_config.in_dim` (keeps `:139-140`);
    - `encoder` equals `encoders[0]` on the 4 identity keys, so the legacy readers
      (`analysis_service.py:284-288`, `pipeline.py:96-103`) keep working. VISION §5.3's `"encoder": null`
      is superseded (07 D-29 and 09 D-16 agree);
    - `feature_composition == FEATURE_COMPOSITION`;
    - `calibration` is null or `{method ∈ CALIBRATION_METHODS, temperature: finite with 0 < T ≤ 1000, fitted_on: non-empty str, …free keys}`;
    - `training.cv`, if present, is a mapping whose `cv_split_sha256` is 64-hex.
  - `abmil` accepts N ≥ 1 parts (plain concatenation). Architecture-specific rules belong to Phase 9.
  - `summary()` (`:149-165`) adds `format_version`, `encoder_ids` and `calibrated: bool`.
    `ModelRegistry` is unchanged.
  - Old code reads a 1.1 file as `invalid` ("Unsupported checkpoint format_version '1.1'", `:120-121`),
    the safe failure CTR-01 accepts. Every new checkpoint, including the output of an unmodified
    `train_mil.py`, is 1.1.
- **D-19:** Factory `src/ai/wsi_ai/models/factory.py`. Torch is imported only inside `build_model`.
  ```python
  ARCHITECTURES: dict[str, tuple[str, str]] = {"abmil": ("wsi_ai.models.abmil:ABMIL", "wsi_ai.models.abmil:ABMILConfig")}
  def register_architecture(name: str, model_target: str, config_target: str) -> None   # idempotent; conflicting → ValueError
  def supported_architectures() -> tuple[str, ...]
  def build_model(architecture: str, model_config: Mapping[str, Any]) -> "torch.nn.Module"
      # config_cls.from_dict(dict(model_config)); unknown → CheckpointError("Unsupported architecture '<x>'.")
  ```
  - `wsi_ai/models/__init__.py` re-exports it and stays torch-free.
  - `load_checkpoint` (`:263-290`) calls `build_model(contract.architecture, contract.model_config)`
    instead of `ABMIL(...)` at `:285`. The strict-load text "Weights do not match the declared
    architecture" (`:286-289`, asserted by `test_abmil_and_checkpoint.py:175-181`) is kept.
  - A test asserts that every `SUPPORTED_ARCHITECTURES` entry is registered.
  - `experiments/register_model.py` needs no change; a 1.1 registration is tested in 05-03.

### E. Multi-part bags, compatibility, bag key, pins (CTR-02..04, R-06, R-08)
- **D-20:** Bag types (`training/bag_dataset.py:70-78`):
  ```python
  @dataclass(frozen=True)
  class BagPart: feature_id: str; feature_dir: Path; encoder_id: str; embedding_dim: int; feature_manifest: dict[str, Any]
  @dataclass(frozen=True)
  class BagRecord:                         # legacy fields kept (train_mil.py:150-159, test_training.py:160-161)
      slide_id: str; label_index: int
      feature_id: str                      # the part id, or bag_feature_key(part ids) for >1 part
      feature_dir: Path; patch_count: int
      embedding_dim: int                   # sum of part dims
      feature_manifest: dict[str, Any]     # part 0
      parts: tuple[BagPart, ...] = ()      # () = a legacy single-part record
      extraction_id: str | None = None
  ```
- **D-21:** `resolve_bags`:
  `resolve_bags(processed_dir, dataset, slide_ids, selectors: FeatureSelector | Sequence[FeatureSelector], *, extraction_ids: Mapping[str, str] | None = None) -> (bags, missing, notes)`.
  - **One selector:** exactly today's behaviour (the newest match plus a note, `:98-104`), with the
    optional extraction pin; `parts` has one entry.
  - **Several selectors:**
    1. collect the candidates per selector;
    2. group them by `(identity.extraction_id, identity.manifest_fingerprint)`;
    3. keep only groups with ≥ 1 match for every selector, taking the newest per selector within a group
       and noting any ambiguity;
    4. pick the newest group (max part `created_at`, ties by `extraction_id`) and open every part;
    5. if `cross_part_problems` (D-23) is non-empty, the slide is missing and a note is recorded.
  - Parts are never taken from different extractions, and they follow selector order (= contract order).
  - The mixed-dimension check (`:122-124`) applies to the total dimension.
  - The extraction pin (Phase 7 D-15) keeps only candidates whose `extraction_id` equals
    `extraction_ids[slide_id]`.
- **D-22:** `FeatureBagDataset.__getitem__` (`:156-165`).
  - It loads every part and asserts each has `patch_count` rows, else `FeatureCacheError`.
  - It concatenates along axis 1 only when there are ≥ 2 parts.
  - It then draws **one** `keep` set with the unchanged `default_rng([seed, epoch, i])` (`:162-164`).
  - A single-part bag is byte-identical to Phase 3 (tested).
- **D-23:** `check_features_compatibility(contract, manifests: Sequence[Mapping]) -> list[str]` (torch-free,
  `checkpoint.py`).
  - The part count must equal `len(contract.encoders)`.
  - Each part gets the `:198-213` checks against its own entry: identity keys, feature algorithm, part
    `embedding_dim`, patch signature.
  - Across parts, `cross_part_problems(manifests)` requires identical `identity.slide_id`,
    `slide_version`, `extraction_id`, `manifest_fingerprint` and `patch_count` (R-07; 09 D-15).
  - The prefix `part k (<role>): ` is added only when there are ≥ 2 parts. So the kept one-part wrapper
    `check_feature_compatibility(contract, m)` returns today's strings, and
    `MILPredictor.validate_features` (`predictor.py:64-69`) keeps using it.
- **D-24:** `bag_feature_key(feature_ids: Sequence[str]) -> str` (`inference/results.py`, torch-free).
  - Each id must match `^feat_[0-9a-f]{16}$`; no duplicates; non-empty input.
  - One id returns itself. More ids return `"+".join(ids)` in **contract order**, never sorted (the
    sorted-set job dedup key is Phase 8's `feature_job_key`).
  - `compute_inference_id(feature_key, model_id, model_weights_sha256)` keeps its formula
    (`results.py:28-31`), and `INFERENCE_PIPELINE_VERSION` stays "1.0.0" (Phase 9 bumps it once, R-08).
- **D-25:** Pipeline guard. Right after `load_contract` (`pipeline.py:87`) and before any extraction,
  `run_slide_inference` refuses a contract with ≥ 2 encoders:
  `IncompatibleCheckpointError("Multi-encoder inference is not available in this version.")` →
  `incompatible_model`. Phase 8 D-33 then adds only the API-side 422, and Phase 9 removes both.
- **D-26:** Regression pins (`src/ai/tests/test_contract_regression_pins.py`):
  - `ENCODER_SPECS["resnet50_trunc_imagenet"].preprocessing.fingerprint() == "527fffca099d25b1"`.
  - `FeatureCacheIdentity(**CMU1_IDENTITY).feature_id() == "feat_4f087f39734f8c14"`, with this literal
    identity: `{slide_id: slide_f1b85e66658ec8c9, slide_version: "177552579:1758733540000000000:748773",
    extraction_id: ext_8517d0cebf0b6e74, manifest_fingerprint: a66ef456f166426b869a14c942ed0ab4f5ed415b3efa661bd73c9668b3fb33da,
    encoder_id: resnet50_trunc_imagenet, encoder_version: "1.0.0",
    encoder_weights_sha256: 0676ba61b6795bbe1773cffd859882e5e297624d384b6993f7c9e683e722fb8a,
    preprocessing_fingerprint: 527fffca099d25b1, feature_algorithm: frozen_encoder_patch_features,
    feature_algorithm_version: "1.0.0"}`.
  - A skip-guarded real check recomputes the same id from
    `data/processed/slide_f1b85e66658ec8c9/features/feat_4f087f39734f8c14/feature_manifest.json`, and from
    `FeatureCacheIdentity.build(load_patch_manifest(<slide dir>/ext_8517d0cebf0b6e74), …)`.
  - `compute_inference_id(bag_feature_key(["feat_4f087f39734f8c14"]), "pin_abmil_v1", "0"*64) == "inf_ec4db68eb1718257"`.
    Phase 9 updates this literal in its bump commit.
  - `FEATURE_ALGORITHM_VERSION == "1.0.0"` and `INFERENCE_PIPELINE_VERSION == "1.0.0"`; the field-name
    tuples of `PreprocessingConfig` and `FeatureCacheIdentity` are pinned, so no field can be added.

### F. Trainer and the run_training seam (TRN-01, R-11)
- **D-27:** `TrainingConfig` (`trainer.py:36-58`). Existing fields and defaults are unchanged, so a Phase 3
  config trains exactly as before (pinned). New:
  ```python
  @dataclass(frozen=True)
  class LRSchedulerConfig:
      type: str = "none"          # "none" | "reduce_on_plateau"
      factor: float = 0.5         # R-11; PyTorch's 0.1/10 would never fire before patience-5 early stopping (VISION §8)
      patience: int = 2
      min_lr: float = 1e-6
      threshold: float = 1e-4     # PyTorch default; mode "min", threshold_mode "rel"
      cooldown: int = 0
      @classmethod
      def coerce(cls, value: "None | str | Mapping | LRSchedulerConfig") -> "LRSchedulerConfig"
  # added to TrainingConfig:
      lr_scheduler: LRSchedulerConfig | Mapping | str | None = None   # coerced in __post_init__ (object.__setattr__)
      grad_accum_bags: int = 1                                         # >= 1
  ```
  - `to_dict()` gives the nested mapping.
  - `selection_metric: val_loss` already exists (`trainer.py:29-33`); it is now tested together with
    restore-best.
- **D-28:** `train_mil(model_config, train_ds, val_ds, config, class_names, log=print, *, architecture="abmil") -> TrainingResult`.
  - The model comes from `build_model(architecture, model_config.to_dict())` (replaces `:111`).
    `TrainingResult.model` is an `nn.Module`.
  - **Scheduler.** `ReduceLROnPlateau(optimizer, mode="min", factor, patience, threshold, cooldown, min_lr)`
    steps once per epoch on the finite val loss after `evaluate_bags` (`:142`), whatever
    `selection_metric` is. An lr change is logged.
  - **History records** (`:143-151`) gain `lr` (the lr used in that epoch), `epoch_seconds` and
    `load_seconds` (time spent in `train_ds[i]`).
  - **Accumulation.** `grad_accum_bags == 1` keeps the exact existing per-bag sequence (`:131-140`). For
    k > 1, each bag's loss is divided by its group size (k, or the remainder), and the optimiser steps
    every k bags and at epoch end. The scheduler still steps per epoch.
  - `evaluate_bags` per-slide dicts (`:214-222`) gain `"logits": [float, …]`: raw values, before
    softmax, for temperature fitting.
  - The `compute_class_weights` docstring (`:87`) is corrected to "w_c = N/(K·n_c) over the K present
    classes (paper formula; the sample-weighted mean is 1)". Reports add
    `class_weights_note: "val loss uses the training-fold class weights"`.
- **D-29:** `experiments/configs/train_paper_defaults.yaml` (R-11, VISION §8):
  ```yaml
  schema: train-defaults/1.0
  source: "AGDPF-Net Table 2 mapped to MIL (R-11, VISION §8); deviations P2, P5, R-24"
  required_overrides: [learning_rate]      # chosen by pilot G and shared by all variants (Phase 7)
  lr_selection: {grid: [1.0e-4, 5.0e-4], chosen_on: "repeat 0, V0", rule: "higher mean fold ROC-AUC; |delta| <= 0.005 -> 1e-4"}
  training:
    seed: 1337
    epochs: 100
    weight_decay: 5.0e-4
    lr_scheduler: {type: reduce_on_plateau, factor: 0.5, patience: 2, min_lr: 1.0e-6}
    selection_metric: val_loss
    early_stopping_patience: 5
    class_weighting: inverse_frequency     # w_c = N/(K*n_c) on the training fold
    max_instances_train: 8192
    grad_accum_bags: 1
    deterministic: true
  model: {hidden_dim: 256, attention_dim: 128, dropout: 0.35, gated: true}
  ```
  - `device` is deliberately absent. It is a runtime choice set by each run config, not part of R-11, so
    Phase 7 D-14's "training block equals the defaults" check compares recipe keys only.
  - `wsi_ai.training.runner.load_training_defaults(path) -> dict` and
    `merge_training_config(defaults, overrides) -> (training: dict, model: dict)`.
  - A key under `training:` that is not a `TrainingConfig` field, or a missing `required_overrides`
    key, raises `TrainingConfigError`, so the dataclass default lr 2e-4 can never apply silently.
- **D-30:** Seam `src/ai/wsi_ai/training/runner.py` (torch; the location Phase 7 D-15 asks for):
  ```python
  @dataclass(frozen=True)
  class TrainingContext:
      task: TaskConfig; dataset: LabeledDataset; processed_dir: Path
      selectors: tuple[FeatureSelector, ...]; training_config: TrainingConfig
      architecture: str = "abmil"; model_overrides: Mapping[str, Any] = MappingProxyType({})
      provenance: str = PROVENANCE_TRAINED; model_version: str = "1.0.0"
      extraction_ids: Mapping[str, str] | None = None; missing_features: str = "error"   # "error" | "skip"
      encoder_roles: tuple[str, ...] | None = None      # default ("primary",) or ("part0", "part1", …)
  @dataclass
  class TrainingRunOutput:
      checkpoint_dir: Path; contract: CheckpointContract; model: "nn.Module"   # eval mode, on CPU
      report: dict; predictions: dict[str, list[dict]]; metrics: dict[str, dict | None]
      history: list[dict]; best_epoch: int; stopped_early: bool; epoch_seconds: float | None   # median
  def run_training(ctx, *, train_ids, val_ids, eval_sets: Mapping[str, Sequence[str]], out_dir: Path, model_id: str,
                   seed: int | None = None, learning_rate: float | None = None,
                   training_meta: Mapping[str, Any] | None = None, log=print) -> TrainingRunOutput
  def evaluate_ids(ctx, model, slide_ids, *, device: str = "cpu") -> tuple[dict, list[dict]]
  ```
  - It resolves the bags for each set. Missing bags keep the existing message "slide(s) have no
    compatible feature cache" (`train_mil.py:141-145`).
  - It checks per-part identity and patch-signature consistency across bags (generalising `:149-156`).
  - The model config is `{in_dim: Σ dims, num_classes, **model_overrides}`; then it calls `train_mil`.
  - It evaluates each `eval_sets` entry once, after selection.
  - It writes a 1.1 contract to `out_dir/checkpoint/<model_id>/` via `save_checkpoint`:
    - `encoders[k]` from the part identities, `role` from `encoder_roles`, `license` from the encoder
      spec or null;
    - `task = public_task_dict(task)`;
    - `training` = the existing keys minus `test_metrics`, merged with `training_meta` (for example
      `{"cv": {...}}`).
  - `val_ids` is the model-selection set (the inner split in CV). The seam never evaluates a set it was
    not given, so test access stays with the caller (D-43).
  - **`TrainingContext` is the base of every consumer context (R-41, resolved 2026-09-29).**
    - It is a frozen dataclass designed for subclassing: every field after the five required ones has a
      default, so a subclass may add defaulted fields. `run_training` / `evaluate_ids` accept any
      subclass and read only the base fields.
    - Phase 7 defines `CVContext(TrainingContext)`, adding only `cfg`, `test_ids`, `test_policy` and
      `lease` (all defaulted). Its `model_config` is a read-only property returning `model_overrides`
      (Phase 7's `model_config` **is** `model_overrides`; there is no second field and no copy).
    - Phase 9 supplies only variant overrides: `architecture`, `selectors`, `model_overrides` and
      `encoder_roles`.
    - The runner, the logits in predictions (D-28), the `lr` / `epoch_seconds` / `load_seconds` history
      keys (D-28) and the extraction pins (`TrainingContext.extraction_ids` → D-21) are delivered **here**.
      Consumers call `run_training` and never re-implement or re-schedule them.
    - The effective model config is always `{in_dim: Σ part dims, num_classes, **ctx.model_overrides}`,
      recorded unchanged in `contract.model_config`.
- **D-31:** `experiments/train_mil.py` becomes a thin CLI over the seam. The behaviour and strings asserted
  in `test_experiment_scripts.py:88-136` are kept.
  - **New optional config keys:**
    - `training_defaults: <path>` (D-29) and `architecture: abmil`;
    - `features.encoders: [{role, encoder_id, encoder_weights_dir}]`. The legacy
      `features.encoder_id`/`encoder_weights_dir` becomes a single entry; giving both styles → exit 2;
    - `lease: {enabled: auto|true|false, wait_s: 1800, ollama_host: null, min_free_vram_gib: 1.0}`.
  - **Flags:** `--config`; the D-44 lease flags (they override `lease`); `--new-test-access`,
    `--reason TEXT`, `--confirm-test-access`.
  - **Order:**
    1. validate the config and lease flags (R-26, before any CUDA call);
    2. load task and dataset; `assert_run_dir_allowed`; split; build the selectors;
    3. `gpu_session` (D-44) around `run_training(eval_sets={"train", "val"})`;
    4. the test gate (D-43), then evaluate the test set;
    5. write `report.json` and `run_manifest.json`, then print the stdout summary with
       `resolved_paths_summary`.
  - **Exit codes** follow the shared table (07 D-05; no number is reused with another meaning):
    - 0: ok, including "real test locked, not evaluated";
    - 2: usage or config — undocumented `label_source`, lease off with a non-cpu device, a run dir outside
      runs, a missing `learning_rate` with defaults, `--new-test-access` without `--reason`;
    - 3: integrity — the run dir already exists (today an uncaught `FileExistsError`, `train_mil.py:100`)
      or mixed encoder identities;
    - 4: test access refused;
    - 5: `gpu_busy` (D-44);
    - 6: missing features.
    - The message strings asserted by `test_experiment_scripts.py:120-136` are unchanged, and those tests
      assert only `returncode != 0`.
    - **Shared convention (R-41, XR-12, resolved 2026-09-29).** The 07 D-05 table is the one exit-code
      table for every CLI in Phases 5–9 and 16: 2 config · 3 integrity · 4 test access refused ·
      **5 `gpu_busy`** · **6 missing or misaligned features**. Phase 16's former `75 = gpu_busy` and
      `5 = missing features` are retired.
      - 5 always goes with stderr JSON `{"error": "gpu_busy", "reason": <GpuBusyError.reason>, "message"}`.
      - 6 always goes with `{"error": "missing_features", "n_missing": N, "message"}` (no slide ids or
        paths).
      - Neither code ever falls back to CPU, and the two reason codes are never merged.
  - **`report.json`** keeps every existing key and adds `schema: "train-report/1.1"`, `architecture`,
    `encoders[]`, `feature_selection.selectors[]` (`selector` = the first, kept),
    `test_access{status, count, access_index, is_new, test_set_sha256, lock_file_rel}` and
    `class_weights_note`. `task` is `public_task_dict(task)`.

### G. Evaluation library (EVL-01, R-36)
The existing convention (`metrics.py:1-13`) holds throughout:
- scalar functions return `(value | None, reason | None)`;
- structured results are frozen dataclasses with `reason: str | None` and `to_dict()`;
- NumPy + SciPy only, with scipy imported inside functions and never torch.

- **D-32:** `evaluation/metrics.py` additions.
  - `balanced_accuracy(y_true, y_pred, num_classes)`: the mean recall over the task's classes; `None` if
    a class is absent.
  - `average_precision(y_binary, scores)`: step-wise over distinct thresholds, ties grouped, never
    interpolated.
  - `brier_score(y_true, y_prob, *, scale_by_half=None)`: the Σ_c form; `None` means halved for C = 2,
    so the binary score is mean (p−y)² in [0, 1].
  - `negative_log_likelihood(y_true, y_prob, *, eps=1e-15)` and
    `nll_from_logits(y_true, logits, temperature=1.0)` (stable log-softmax).
  - `classification_metrics` (`:22-88`) adds `balanced_accuracy`, `brier`, `nll`, and per-class
    `average_precision` + `prevalence`; the existing keys are unchanged.
- **D-33:** `evaluation/calibration.py`.
  - `expected_calibration_error(y_true, y_prob, *, n_bins, strategy: "equal_width"|"equal_mass") -> CalibrationResult(value, bins, reason)`:
    - uses the top-label confidence (argmax; ties → the lower index);
    - equal-width bins are `[0, 1/n]` and then `(lo, hi]`;
    - equal-mass bins are `np.array_split` of the stable confidence sort;
    - each bin is `ReliabilityBin(lower, upper, count, mean_confidence, accuracy)`, and counts are always
      reported.
  - `calibration_summary(y_true, y_prob, *, equal_mass_bins=5, equal_width_bins=10) -> {brier, nll, ece_em5, ece_ew10, reliability_em5, reliability_ew10}`.
  - `fit_temperature(logits, y_true, *, log_t_bounds=(-3.0, 3.0), xatol=1e-6) -> TemperatureFit(temperature, log_t, nll_before, nll_after, n, converged, at_bound, method="minimize_scalar_bounded(log T)")`.
  - `apply_temperature(logits, temperature) -> probs`: requires a finite T > 0; the argmax is unchanged.
  - n = 0 → `None` + reason. T is never fitted on the test set (documented; Phase 16 asserts it).
- **D-34:** `evaluation/stats.py` — the single implementation (R-36):
  ```python
  def cluster_bootstrap_indices(clusters: Sequence[Hashable], *, strata: Sequence[Hashable] | None = None,
                                n_boot: int = 10000, seed: int = 1337) -> list[np.ndarray]
  def cluster_bootstrap(statistic: Callable[[np.ndarray], float | None], clusters, *, strata=None, n_boot=10000,
                        seed=1337, confidence=0.95) -> BootstrapResult
      # value, ci_low, ci_high, n_boot, n_undefined, n_clusters, n_samples, seed, method="percentile", reason
  def corrected_repeated_cv_ttest(differences, test_train_ratio: float, *, confidence=0.95,
                                  alternative="two-sided") -> TTestResult   # t = mean/sqrt((1/J + ratio)·s²), df = J−1
  def corrected_cv_mean_ci(values, test_train_ratio: float, *, confidence=0.95) -> MeanCI
  def holm_adjust(p_values: Mapping[str, float | None] | Sequence[float | None]) -> "same shape"   # step-down, monotone, ≤ 1
  def paired_permutation_test(a, b=None, *, alternative="two-sided", exact_max_n=16, n_permutations=10000,
                              seed=1337) -> PermutationResult    # sign flips on d = a − b
  def mcnemar_exact(b: int, c: int) -> McNemarResult;  def mcnemar_from_predictions(y_true, pred_a, pred_b) -> McNemarResult
  def dz_effect_size(differences) -> tuple[float | None, str | None]          # mean / sd(ddof=1)
  def win_tie_loss(differences, *, tie_tolerance=0.0) -> dict[str, int]
  def welch_ttest(a, b) -> WelchResult;  def cohens_d_pooled(a, b) -> tuple[float | None, str | None]
  def paper_style_comparison(a, b) -> dict
      # label: "paper-style (Welch + pooled-SD Cohen's d; anti-conservative, assumptions violated; comparability only)"
  ```
  - **Cluster resampling.**
    - Unique clusters are sorted by `str(key)` within each stratum, and strata are processed in sorted
      order, with `np.random.default_rng(seed)`.
    - Each replicate draws `len(stratum clusters)` clusters with replacement (`rng.integers`), taking
      members in ascending index order.
    - A stratum that varies within a cluster raises `ValueError`.
    - The result is independent of input order. Phase 16 D-15 `bootstrap_indices` and Phase 17's group
      bootstrap wrap this function.
    - `BootstrapResult.to_dict()` = `{value, ci95, ci_method, n_clusters, n_samples, undefined_resamples, reason}`
      (Phase 16 D-16 keys).
  - **Permutation.**
    - The statistic is the mean difference; zero differences are kept.
    - Exact mode (n ≤ 16): p counts `|T*| ≥ |T_obs| − 1e-12` over all 2ⁿ sign vectors, vectorised
      (65,536 at n = 16).
    - Monte-Carlo mode (n > 16): `p = (1 + #{|T*| ≥ |T_obs|}) / (1 + B)`.
    - The result reports `method ∈ {"exact", "monte_carlo"}` and `n_permutations`.
  - **Undefined cases** return `None` + reason, never 0 or 1: J < 2 or s² = 0 (t-test), n = 0
    (permutation), b + c = 0 (McNemar), no clusters (bootstrap).
  - **Generic Monte-Carlo p-value** (requested by Phase 7 D-24 for the site/scanner probe permutations):
    `monte_carlo_p_value(observed: float, null_values: Sequence[float], *, alternative="greater") -> tuple[float | None, str | None]`.
    It returns `p = (1 + #{null ≥ observed}) / (1 + B)`, using `|·|` for `"two-sided"` and `≤` for
    `"less"`. B = 0 gives `None` + reason. `paired_permutation_test`'s Monte-Carlo branch calls it, so the
    +1 correction exists once.
- **D-35:** `evaluation/uncertainty.py`.
  - `wilson_interval(successes, n, *, confidence=0.95) -> ((low, high) | None, reason)`, closed form.
  - `patient_cluster_bootstrap(metric_fn, y_true, y_score, patient_keys, *, n_boot=10000, seed=1337, confidence=0.95, stratify_by_label=True) -> BootstrapResult`.
    - `metric_fn(y_true[idx], y_score[idx]) -> float | None`; `None` is counted as an undefined resample.
    - It delegates to `stats.cluster_bootstrap` with strata = each patient's label (the "patient-cluster
      stratified bootstrap", EVALUATION §3.5).

### H. Pre-registration, run manifest, test lock (EVL-02, EVL-03)
- **D-36:** `evaluation/protocol.py` (torch-free).
  - API: `load_protocol(path=None, *, require_frozen=True) -> dict` (default path
    `eval_protocol_path()`), `validate_protocol(data, *, require_frozen) -> list[str]`,
    `protocol_file_sha256(path=None) -> str` (sha256 of the file bytes), `PROTOCOL_SCHEMA = "eval-protocol/1.0"`
    and `REQUIRED_KEYS`. Phase 7 adds `check_amendment` and `record_pilot_g` here.
  - The default fails closed, so 07 D-11's `load_protocol(path)` refuses a template. The run-manifest
    writer and the template test pass `require_frozen=False` explicitly.
  - Always required:
    - `schema`; `protocol_version` (int ≥ 1); `status ∈ {template, frozen}`; `primary_metric == cv_roc_auc`;
    - `hypotheses.H1/H2/H3.{a,b}`; `alpha ∈ (0,1)`; `multiplicity.{method: holm, family ⊆ hypotheses}`;
    - `ci.{fold_level, pooled_oof, test}`; `bootstrap.{B ≥ 1000, seed, method: percentile}`;
      `ece_bins.{equal_mass, equal_width}`;
    - `calibration.{method: temperature, fitted_on: pooled_oof_logits, never_fit_on_test: true}`;
    - `deployed_variant`; `cv.{grouping, n_folds, n_repeats}`; `test.policy`; `amendments` (a list).
  - With `require_frozen`: `status: frozen`, plus non-null `task_id`, `cohort_id` and a 64-hex
    `label_csv_sha256`.
  - The protocol → `CVConfig` mapping lives in `splits.py` (05-01), so 05-04 does not import 05-01:
    `CVConfig.from_protocol_cv(cv_block: Mapping, *, sensitivity=False) -> CVConfig` reads the D-37 `cv`
    keys (or `cv.sensitivity` overlaid on them). The 05-03 test
    `test_template_cv_block_equals_r41_configs` asserts that the committed template maps onto
    `SITE_CV_5X3` / `PATIENT_SENSITIVITY_CV_5X3` (D-10, R-41). Phase 7's freeze asserts the same for the
    frozen protocol and exits 3 on drift, so nobody builds a `CVConfig` from YAML by hand.
- **D-37:** `experiments/configs/eval_protocol.yaml` (a committed template). The key names follow 07 D-11,
  so Phase 7 only fills in values and freezes it:
  ```yaml
  schema: eval-protocol/1.0
  protocol_version: 1
  status: template                     # Phase 7 sets frozen (+ task_id, cohort_id, label_csv_sha256) before pilot G
  task_id: null
  cohort_id: null
  label_csv_sha256: null
  primary_metric: cv_roc_auc
  co_reported: [balanced_accuracy, accuracy, macro_f1, brier]
  cv:
    grouping: site
    n_folds: 5
    n_repeats: 3
    test_strategy: predefined
    fold_columns: [fold, null, null]   # null = make_cv_split seeded assignment (seed + r); Phase 6 writes only `fold` (06 D-25, 07 D-13)
    seed: 1337
    fold_class_balance_tolerance: 2
    fold_size_tolerance: 0.25
    inner_split: {grouping: patient, stratified: true, fraction: 0.15, seed_rule: "seed+100*r+k"}
    unit_seed_rule: "seed+100*r+k"
    refit: {inner_val_fraction: 0.15, seed: 1337}
    sensitivity: {grouping: patient, test_strategy: predefined, fold_columns: null, variants: [V0, V4]}   # = PATIENT_SENSITIVITY_CV_5X3 (D-10)
  training_defaults: train_paper_defaults.yaml
  lr_selection: {grid: [1.0e-4, 5.0e-4], variant: V0, repeat: 0, metric: mean_fold_roc_auc, tie_tolerance_auc: 0.005, tie_break: lower_lr}
  shared_hparams: {learning_rate: null, selected_by: pilot_g, pilot_run_id: null, pilot_summary_sha256: null}
  hypotheses:
    H1: {a: V4, b: V3, claim: "channel attention helps"}
    H2: {a: V3, b: best_single_branch, comparator_rule: "V1 or V2 with higher CV mean ROC-AUC", claim: "fusion helps"}
    H3: {a: V4, b: V0, claim: "new encoders beat the baseline"}
    descriptive: [[V1, V2], [V5, V4]]
  alpha: 0.05
  multiplicity: {method: holm, family: [H1, H2, H3]}
  tests: {primary: corrected_repeated_cv_t, paper_style: welch_holm_cohen_d_comparability_only}
  stats: {tie_tolerance: 0.0, permutation: {exact_max_n: 16, mc_permutations: 10000, seed: 1337}}
  ci: {fold_level: corrected_repeated_cv_t, pooled_oof: patient_cluster_stratified_bootstrap, test: [patient_cluster_stratified_bootstrap, wilson]}
  bootstrap: {B: 10000, seed: 1337, method: percentile}
  ece_bins: {equal_mass: 5, equal_width: 10}
  calibration: {method: temperature, fitted_on: pooled_oof_logits, repeats: 3, log_t_bounds: [-3.0, 3.0], apply_to: refit, never_fit_on_test: true, headline_metric: brier}
  deployed_variant: V4
  baseline_variant: V0
  test: {policy: locked_until_phase16, unlock_phase: 16, lock_key: test_set_sha256}
  shortcut_review_trigger: {cv_roc_auc_mean_gt: 0.95}
  wording: {no_difference: "no detectable difference at this sample size", better_requires: holm_adjusted_corrected_test}
  amendments: []
  ```
- **D-38:** `evaluation/run_manifest.py` (torch-free). Constants: `RUN_MANIFEST_SCHEMA = "run-manifest/1.0"`
  and `HONESTY_LEVELS = ("IMPLEMENTED", "SYNTHETIC-TESTED", "REAL-VERIFIED", "TRAINED-ON-REAL", "BLOCKED")`.
  ```python
  def make_run_id(kind: str, config_sha256: str, *, now=None) -> str      # "YYYYMMDD-HHMM_<kind>_<sha8>" (EVALUATION §7)
  def honesty_level_for(provenance: str) -> str                           # training runs: synthetic_test_fixture → SYNTHETIC-TESTED; trained_on_labeled_data → TRAINED-ON-REAL
  def git_state(repo: Path | None = None) -> dict                         # {commit, dirty, branch}; nulls + "reason" without git (5 s timeout)
  def hardware_snapshot() -> dict   # platform, cpu_count, /proc/meminfo MemTotal/MemAvailable, nvidia-smi name/driver/memory; no torch, no CUDA
  def software_snapshot() -> dict   # python + importlib.metadata versions (numpy, scipy, h5py, PyYAML, torch, torchvision, timm, openslide-python) + wsi_ai; imports nothing
                                    # (not checkpoint.software_versions(), which imports torch, checkpoint.py:293-311)
  def write_run_manifest(run_dir: Path, *, run_id, kind, honesty_level, config_path=None, config_sha256=None,
                         data: Mapping, split: Mapping | None = None, models=(), encoders=(), seeds=None,
                         gpu_lease=None, test_access=None, deviations=(), extra=None, status="completed") -> Path
  def update_run_manifest(run_dir, **changes) -> Path;  def load_run_manifest(run_dir) -> dict
  ```
  - Written fields:
    - `schema, run_id, kind, status, created_at, finished_at, honesty_level`;
    - `git{commit, dirty, branch}`;
    - `command{cli, argv}`, with absolute paths in argv reduced to repo-relative paths or basenames;
    - `config{path, sha256}`;
    - `eval_protocol{path: "experiments/configs/eval_protocol.yaml", sha256, status, protocol_version}`,
      recorded automatically (EVL-03: hashed into every run manifest; a missing file raises
      `RunManifestError`);
    - `data{task_id, dataset_sha256, source}`, `split{kind, sha256, test_set_sha256}`;
    - `models[{model_id, role, weights_sha256}]`,
      `encoders[{encoder_id, encoder_version, encoder_weights_sha256, preprocessing_fingerprint}]`;
    - `seeds, hardware, software, gpu_lease, test_access, test_access_count, deviations[]`.
  - `extra` keys are merged at top level, so Phases 16/17 can add their kind-specific keys; they may not
    collide with core keys.
  - The write is atomic. `run_dir` must pass `assert_run_dir_allowed`, the whole payload passes
    `assert_no_absolute_paths`, and `honesty_level` must be in `HONESTY_LEVELS`.
  - Non-training artifact kinds pass their level explicitly; prepare and freeze-split runs are
    REAL-VERIFIED (07-REVIEW).
- **D-39:** `evaluation/test_lock.py` (torch-free; EVALUATION §3.3):
  ```python
  class TestAccessRefused(RuntimeError): error_code = "test_access_refused"   # attrs: reason_code, access_count
  @dataclass(frozen=True)
  class TestAccessGrant: task_id: str; test_set_sha256: str                 # the lock key, always recorded (16 D-07)
                         access_index: int; test_access_count: int; subject_sha256: str; is_new: bool
                         acquired_at: str; reason: str | None; lock_file_rel: str; lock_file_sha256_after: str
  def canonical_json(obj) -> str             # json.dumps(obj, sort_keys=True, separators=(",", ":"))
  def subject_sha256(subject: Mapping) -> str    # sha256(canonical_json(subject)); the caller drops created_at (= 16 D-06)
  class TestLock:
      def __init__(self, task_id: str, test_set_sha256: str, *, root: Path | None = None)   # root = eval_locks_dir()
      path: Path                                 # <root>/<task_id>/<test_set_sha256>.json
      def access_count(self) -> int;  def accesses(self) -> list[dict]
      def acquire(self, subject: Mapping, *, subject_kind: str, run_id: str, honesty_level: str,
                  protocol_sha256: str | None = None, new_access: bool = False, reason: str | None = None,
                  confirm_first_access: bool = False) -> TestAccessGrant
  def write_test_access_record(run_dir: Path, grant: TestAccessGrant) -> Path    # <run_dir>/test/test_access.json
      # schema "test-access/1.0": {schema, task_id, test_set_sha256, access_index, test_access_count, subject_sha256, is_new,
      #  acquired_at, reason, lock_file_rel, lock_file_sha256_after} — every field of the grant; no absolute path; required, not optional
  def access_count_line(count: int) -> str       # "Held-out test accessed {count} time(s)"
  ```
  - **Key.** `task_id` must match `TASK_ID_PATTERN` and `test_set_sha256` must be 64-hex, which rules out
    path traversal. The key is the **content of the test set** (`splits.test_set_sha256`), not the sha of
    a split file, so regenerating a split file cannot reset the counter. The subject is a generic mapping,
    which covers Phase 17 D-10.
  - **Key contract for consumers (R-41, XR-01, resolved 2026-09-29).**
    - `test_set_sha256` = `cv_split.json` `test.slide_ids_sha256` = `CrossValidationSplit.test_set_sha256`
      = 16 D-06 `test_slide_ids_sha256`. `cv_split_sha256` (the file sha) is **provenance only**: it may
      appear in a subject, a run manifest or an access record, never in the lock path.
    - Changing dev folds, repeat seeds or serialisation changes the file sha but never the lock path or
      the access count.
    - The Phase 7 and Phase 9 preflights and the Phase 16 access records all use this one key.
    - One helper keeps consumers from keying by the file:
      `TestLock.from_cv_split_dict(cv_split: Mapping, *, root=None) -> TestLock`. It requires
      `schema == "cv-split/1.0"`, takes `task_id` and `test.slide_ids_sha256`, and recomputes the sha from
      `test.slide_ids` with a stdlib copy of `test_set_sha256`, so `test_lock.py` stays numpy-free. A
      mismatch raises `ValueError`.
    - The status CLI accepts `--cv-split PATH` as an alternative to `--task-id`/`--test-set-sha256`.
  - **Rules:**
    1. A subject already accepted → an idempotent grant (`is_new=False`, count unchanged, and an
       evaluation `{run_id, at}` is appended).
    2. Count 0 → access 1 is granted. The exception: `honesty_level == "TRAINED-ON-REAL"` without
       confirmation is refused with `first_access_requires_confirmation`.
       - Confirmation is `confirm_first_access=True` (Phase 16 `--confirm-unlock`; `train_mil.py
         --confirm-test-access`), or `new_access=True` with a valid reason (the 07 D-03(d) exception path).
    3. Count ≥ 1 and a new subject → refused with `new_test_access_requires_reason`, unless
       `new_access=True` and `reason` has ≥ 10 non-space characters (else `reason_too_short`). That grants
       access count+1 and records the reason.
  - **File (`test-lock/1.0`):**
    `{schema, task_id, test_set_sha256, created_at, access_count, accesses[{access_index, subject_kind, subject_sha256, subject, protocol_sha256, honesty_level, reason, new_access_flag, first_run_id, at, git_commit, evaluations[{run_id, at}]}], refusals[{at, run_id, reason_code, subject_sha256}]}`.
    Every read-modify-write holds `FileLock(<path>.lock).acquire(timeout_s=30)` (D-40) and replaces the
    file atomically. Nothing else writes it.
  - **Names.** `TestLock`, `TestAccessRefused` and `TestAccessGrant` keep the names consumers expect
    (07 D-03), and each sets `__test__ = False` so pytest never collects them from test modules.
  - **CLI (read-only):** `python -m wsi_ai.evaluation.test_lock status (--task-id T --test-set-sha256 S | --cv-split PATH) [--root DIR]`
    prints a JSON summary `{task_id, test_set_sha256, lock_file_rel, access_count}`. The Phase 7/9
    preflights read the count this way or through `TestLock.from_cv_split_dict(...).access_count()`.

### I. GPU arbitration (RUN-01, R-02, R-26)
- **D-40:** `src/ai/wsi_ai/runtime/filelock.py` (stdlib).
  - `FileLock(path)` provides `try_acquire() -> bool`, `acquire(timeout_s=0.0, poll_s=0.1)` (raises
    `LockBusyError`), `release()` and `held`.
  - The fcntl `flock(LOCK_EX|LOCK_NB)` code and its O_EXCL fallback move verbatim from
    `feature_store._FileLock` (`feature_store.py:259-296`).
  - `_FileLock` stays in `feature_store.py` as a subclass that raises `FeatureCacheBusyError` with the
    same messages, so `test_feature_cache_and_extraction.py:133` is unchanged.
  - This is one implementation, and `gpu_lease.py` therefore imports neither numpy nor `patch_manifest`.
  - The public `pid_alive(pid: int, proc_start_ticks: int | None = None) -> bool` also lives here: it
    uses `os.kill(pid, 0)` and, on Linux, compares the `/proc/<pid>/stat` start ticks. `read_holder`
    (D-41) uses it. It is the shared home Phase 14 asked for (14 D-02 moves the `job_service.py:35-44`
    copy onto it), so there is one liveness rule.
- **D-41:** `src/ai/wsi_ai/runtime/gpu_lease.py` (stdlib only; importable by the API, Phase 14 D-03):
  ```python
  GPU_LOCK_FILENAME = "gpu.lock"; HOLDER_SCHEMA = "gpu-lease-holder/1"; HOLDER_KINDS = ("job", "cli")
  DEFAULT_OLLAMA_HOST = "http://127.0.0.1:11434"; DEFAULT_LEASE_WAIT_S = 1800.0
  DEFAULT_MIN_FREE_BYTES = 2 * 1024**3; TRAINING_MIN_FREE_BYTES = 1 * 1024**3; CUDA_CONTEXT_RESERVE_BYTES = 512 * 1024**2
  class GpuBusyError(RuntimeError):
      error_code = "gpu_busy"
      def __init__(self, message: str, *, reason: str, holder: "LeaseHolder | None" = None,
                   free_bytes: int | None = None, required_bytes: int | None = None)
      # reason ∈ {"lease_timeout", "ollama_unload_timeout", "insufficient_vram", "insufficient_vram_post_init"}
  class GpuLeaseConfigError(ValueError): ...
  @dataclass(frozen=True)
  class LeaseHolder: holder_kind: str; holder_id: str; pid: int; purpose: str; job_type: str | None
                     acquired_at: str; updated_at: str; progress: dict | None; hostname: str; proc_start_ticks: int | None
  class GpuLease:                                        # context manager
      def __init__(self, lock_path: Path | None = None, *, holder_kind: str, holder_id: str, purpose: str,
                   job_type: str | None = None)          # None → gpu_lock_path(); a relative path → ValueError
      def acquire(self, timeout_s: float = 0.0, *, poll_s: float = 0.5,
                  on_wait: Callable[[LeaseHolder | None], None] | None = None) -> "GpuLease"
      def release(self) -> None
      def update_holder(self, *, progress: Mapping[str, int] | None = None) -> None
      held: bool; waited_s: float; lock_path: Path; read_holder = staticmethod(read_holder)
  def read_holder(lock_path: Path | None = None) -> LeaseHolder | None
  def resolve_ollama_host(host: str | None = None) -> str     # arg → $WSI_OLLAMA_HOST → default; loopback http(s) only
  @dataclass(frozen=True)
  class UnloadReport: host: str; reachable: bool; loaded_before: tuple[str, ...]; unloaded: tuple[str, ...]
                      foreign: tuple[str, ...]; still_loaded: tuple[str, ...]; elapsed_s: float
  def unload_ollama_models(host: str | None = None, *, timeout_s: float = 10.0, poll_s: float = 0.5,
                           request_timeout_s: float = 2.0, known_models: Collection[str] = ()) -> UnloadReport
  def query_gpu_memory(device_index: int = 0, *, timeout_s: float = 5.0) -> tuple[int, int] | None   # (free, total) bytes
  @dataclass(frozen=True)
  class HeadroomReport: measured: bool; method: str; device_index: int; free_bytes: int | None
                        total_bytes: int | None; required_bytes: int; waited_s: float
  def check_cuda_headroom(required_bytes: int = DEFAULT_MIN_FREE_BYTES, *, device_index: int = 0, retry_s: float = 30.0,
                          poll_s: float = 1.0, context_reserve_bytes: int = CUDA_CONTEXT_RESERVE_BYTES,
                          query=query_gpu_memory, clock=time.monotonic, sleep=time.sleep) -> HeadroomReport
  def lease_required(device: str, mode: str = "auto", *, cuda_available: bool | Callable[[], bool]) -> bool
  ```
  - **Lease.**
    - A flock on `gpu.lock`. After acquiring it, the holder atomically writes the sidecar `gpu.lock.json`
      (tmp + `os.replace`; the `gpu-lease-holder/1` fields above; UTC ISO-8601 `Z` times).
    - `release()` deletes the sidecar only if it still names this pid and holder, then closes the fd.
    - The kernel drops the flock when the process dies. A stale sidecar is ignored, because `read_holder`
      requires a live pid (`os.kill(pid, 0)`) and, on Linux, matching `/proc/<pid>/stat` start ticks.
    - `read_holder` never probes the flock, which would race real acquirers (14 D-02).
    - A second `GpuLease` on the same path in the same process is also excluded (separate open file
      description). `on_wait` runs at most every 2 s.
    - A timeout raises `GpuBusyError(reason="lease_timeout")` with the message "GPU busy: held by <kind>
      '<purpose>' (pid N) since <time>; waited <s> s." It never contains a path.
  - **Unload.**
    1. `GET /api/ps`.
    2. For each loaded model, `POST /api/generate {"model": name, "keep_alive": 0}` (the documented
       unload; never a pull, ADR-28).
    3. Poll `/api/ps` until none remain. Still loaded after `timeout_s` →
       `GpuBusyError(reason="ollama_unload_timeout")`.
    - A refused connection or timeout on the first probe gives `reachable=False` and no error: nothing
      can be loaded.
    - Other apps' models are unloaded too and named in a warning. `foreign` = loaded names not in
      `known_models` (Phase 14 passes `LLM_SPECS`).
    - It uses stdlib `urllib.request`, so there is no new dependency.
  - **Headroom (before CUDA init, creates no context).**
    - It queries `nvidia-smi --query-gpu=memory.free,memory.total --format=csv,noheader,nounits -i <id>`,
      mapping `device_index` through `CUDA_VISIBLE_DEVICES` (an index or a UUID).
    - It needs `free >= required + context_reserve` and polls up to `retry_s`, because VRAM returns a few
      seconds after an unload.
    - Failure raises `GpuBusyError(reason="insufficient_vram", free_bytes, required_bytes)`: "GPU busy:
      <x> GiB free after unloading Ollama models; <y> GiB required."
    - A missing or failing nvidia-smi gives `measured=False` and no error; the post-init check is then the
      gate. Callers that run after CUDA init pass `context_reserve_bytes=0`.
  - **`lease_required`** (the 07 D-06 signature):
    - mode `on` → True; mode `off` → False with device `cpu`, and `GpuLeaseConfigError` with any other
      device;
    - mode `auto`: `"cpu"` → False; `"cuda"`/`"cuda:N"` → True; `"auto"` → `cuda_available`, a bool or a
      callable evaluated lazily;
    - any other device → `GpuLeaseConfigError`.
    - Only the device string and `torch.cuda.is_available()` (no context) are used (R-26).
  - **CLI:** `python -m wsi_ai.runtime.gpu_lease status` prints the holder JSON or `{"held": false}`;
    `unload [--host URL]` unloads.
- **D-42:** Post-init check (`runtime/device.py`; torch imported inside functions only).
  - `verify_cuda_headroom(device: ResolvedDevice, required_bytes: int) -> int` uses
    `torch.cuda.mem_get_info(index)`; too little free memory raises
    `GpuBusyError(reason="insufficient_vram_post_init")`.
  - `set_cuda_headroom_policy(min_free_bytes: int | None)` and `get_cuda_headroom_policy()`.
  - With a policy set, `resolve_device` (`device.py:54-89`) calls `verify_cuda_headroom` when it
    resolves CUDA and this process has not allocated yet (`torch.cuda.memory_reserved(index) == 0`).
    - Every existing call site gets the check without an edit: `analysis_worker.py:80`, `pipeline.py:105`,
      `trainer.py:108`, `prepare_features.py:127`.
    - Later resolutions in the same process never fail because of the process's own allocations.
  - There is never a CPU fallback on `gpu_busy`. `auto` without CUDA keeps today's recorded
    `fallback_reason` (`:79-89`).
- **D-43:** Test gate in `train_mil.py` (D-31), using D-39.
  - After training, it calls
    `TestLock(task_id, test_set_sha256(split.test)).acquire(subject={"checkpoint_sha256s": [weights_sha256]}, subject_kind="checkpoint_set", run_id, honesty_level, protocol_sha256=protocol_file_sha256(), new_access, reason, confirm_first_access)`.
  - A refusal → no test metrics or predictions, `report.test_access.status: "refused"`, exit 4.
  - Real provenance at count 0 without confirmation → `status: "locked_not_evaluated"`, exit 0, and a NOTE
    on stdout. The single real unlock stays with Phase 16 (R-10).
  - Phase 7 D-03(d) later adds a stricter deny-by-default guard before bag resolution (exit 4 for datasets
    with `split == test` rows or a declared cohort). Both guards are compatible.
  - Synthetic provenance → access 1 is granted, which keeps `test_experiment_scripts.py:97` green.
  - Every report prints `access_count_line`.
- **D-44:** `src/ai/wsi_ai/runtime/gpu_session.py` (torch only inside `_torch_cuda_available`):
  ```python
  GPU_BUSY_EXIT_CODE = 5    # the shared exit-code table (07 D-05), used by every GPU CLI (Phases 5, 7, 8, 9, 16, 17)
  def add_gpu_lease_arguments(parser, *, default_min_free_gib: float = 2.0) -> None
      # --gpu-lease {auto,on,off} (auto) · --lease-wait-s FLOAT (1800) · --ollama-host URL (None) · --min-free-vram-gib FLOAT
  def validate_lease_mode(mode: str, device: str) -> None     # = lease_required(device, mode, cuda_available=False) for its error only (R-26)
  @contextmanager
  def gpu_session(*, device: str, mode: str = "auto", holder_kind: str, holder_id: str, purpose: str,
                  wait_s: float = DEFAULT_LEASE_WAIT_S, ollama_host: str | None = None,
                  min_free_bytes: int = DEFAULT_MIN_FREE_BYTES, lock_path: Path | None = None, job_type: str | None = None,
                  on_wait=None, on_stage: Callable[[str], None] | None = None) -> Iterator["GpuSession"]
  @dataclass
  class GpuSession: required: bool; mode: str; lease: GpuLease | None; unload: UnloadReport | None
                    headroom: HeadroomReport | None; def summary(self) -> dict   # no paths
  ```
  - **Order (R-26):**
    1. decide: `auto` → `lease_required`; `on` → always; `off` → only with `cpu`;
    2. acquire the lease;
    3. `on_stage("unloading_llm")` and unload. This happens whenever the lease is held, even for a CPU job,
       because of RAM (14 D-13/D-14);
    4. the pre-init headroom check, only if the device targets CUDA;
    5. `set_cuda_headroom_policy(min_free_bytes)` if CUDA (restored on exit);
    6. yield, then release in `finally`.
  - A process keeps the lease for as long as it holds a CUDA context. Releasing mid-run (Phase 14's yield)
    first calls `torch.cuda.empty_cache()` and accepts the ~0.3–0.4 GiB resident context, which
    `CUDA_CONTEXT_RESERVE_BYTES` covers.
- **D-45:** Worker wiring (`workers/analysis_worker.py:179-209`).
  - The imports sit inside `main()`, so the module's top level still imports only `job_store`
    (invariant 2).
  - For `feature_extraction` and `inference` jobs, `run_job` runs inside
    `gpu_session(device=spec["extraction"]["device"], mode="on", holder_kind="job", holder_id=job.job_id, purpose=job.job_type, job_type=job.job_type, wait_s=spec.get("gpu_lease_wait_s", 1800), ollama_host=spec.get("ollama_host"), min_free_bytes=spec.get("min_free_vram_bytes", DEFAULT_MIN_FREE_BYTES), lock_path=gpu_lock_path(Path(args.db).resolve().parent), on_wait=→progress("waiting_gpu", 0, 1), on_stage=→progress(stage, 0, 1))`.
    This sits inside the existing `try` (`:193-206`), so `gpu_busy` is recorded.
  - `classify_error` (`:136-176`) maps `GpuBusyError` → `gpu_busy`, as its first row.
  - The stage names `waiting_gpu` and `unloading_llm` are Phase 14's (D-12). Phase 14 later moves this
    into its `JobKind`-driven `main()` without changing behaviour.
- **D-46:** CLI wiring. All three CLIs share the same flags, holder ids and exit codes.
  - **`experiments/prepare_features.py`** (`:86-104`, `:127-130`):
    - `add_gpu_lease_arguments(default_min_free_gib=2.0)`;
    - a session with `holder_id=f"prepare_features:{pid}"` and `purpose="batch_features"` (07 D-06),
      spanning `resolve_device` through the end of the slide loop;
    - `session.lease.update_holder(progress={"done": i, "total": n})` after each slide, the hook Phase 14
      D-16 extends;
    - `gpu_busy` → stderr JSON `{"error": "gpu_busy", "reason", "message"}` and exit 5; `off` with a
      non-cpu device → exit 2;
    - the summary JSON gains `gpu_session` and `resolved_paths` (including the lock path).
  - **`experiments/benchmarks/benchmark_feature_extraction.py`** (`:91-189`): the same, with
    `purpose="benchmark"` and mode default `on`; the `--output` default is built from `repo_root()`.
  - **`experiments/train_mil.py`:** as D-31, with `purpose="training"` and `min_free_vram_gib` default 1.0.
- **D-47:** Live verification (RUN-01 R):
  `experiments/benchmarks/gpu_lease_live_check.py --model TAG [--ollama-host URL] [--out experiments/benchmarks/gpu_lease_live.json]`.
  - **Preconditions** (else exit 2 with the reason): CUDA available, resnet weights verified, Ollama
    reachable, `TAG` present in `/api/tags`.
  - **Scenario A (worker).**
    1. Load `TAG` with `POST /api/generate {"model": TAG, "prompt": "", "keep_alive": "10m"}` and poll
       `/api/ps`; record `size_vram` and the nvidia-smi free memory.
    2. Submit a `feature_extraction` job with `device: cuda` on a generated synthetic TIFF into a temporary
       jobs DB, and run `python -m wsi_ai.workers.analysis_worker`.
    3. Record the job status and error code, the feature manifest's `runtime.device`, the unload seconds
       and the VRAM afterwards.
  - **Scenario B (CLI).** Reload `TAG`; run `train_mil.py` on generated synthetic caches with
    `training.device: cuda` and `--gpu-lease on`; record the exit code, lease wait and `device` from
    `report.json`.
  - **Environment.** Both scenarios run with temporary `WSI_EXPERIMENTS_RUNS_DIR` and `WSI_EVAL_LOCKS_DIR`,
    so no real run dir or lock file is created.
    - Scenario B uses the production `gpu_lock_path()`, so it exercises the real lock.
    - Scenario A's worker locks next to its temporary DB (D-45 rule); it never touches `data/jobs/jobs.sqlite3`.
      Its subprocess sets `WSI_JOBS_DIR=<temp jobs dir>` (absolute), which the D-49 guard requires.
  - **Pass rule per scenario:** either the job completed on `cuda:*` and the model is gone from `/api/ps`
    afterwards, or it failed with `gpu_busy` / exit 5. Anything that ran on CPU fails the check.
  - **Output `gpu-lease-live/1.0`:**
    `{honesty_level: "REAL-VERIFIED", measured_at, gpu{name, driver, vram_total_mib}, ollama{version, model, digest}, scenarios[{name, llm_loaded_before, size_vram_bytes, unload_seconds, vram_free_before_mib, vram_free_after_mib, outcome, error_code, device, lease_waited_s}], passed}`.
    It has no paths and is committed. Temporary files live under `tempfile.mkdtemp()` and are deleted.
  - **No internal IDs (R-43, resolved 2026-09-29).**
    - The committed file is a closed schema: exactly the keys above, so there is no `job_id`, slide,
      extraction, feature or inference id and no file name.
    - `scenarios[].name` is a role label from `("worker_feature_extraction", "cli_train_mil")`.
    - `outcome ∈ {"completed_cuda", "gpu_busy", "ran_on_cpu", "failed"}`, and `error_code` is a worker or
      CLI code.
    - The synthetic TIFF and caches are referred to by role only.
    - The writer validates the closed key set before writing.
    - `test_gpu_lease_live_json_public` scans the committed file with
      `wsi_ai.privacy.scan_public_payload(obj, forbid_internal_ids=True)`. It skips with the reason
      "wsi_ai.privacy lands in 06-01" until Phase 6 exists, because 06-01 depends on 05-04 and not the
      reverse. Phase 6's committed-artifact scan covers the file thereafter.

### J. Documentation
- **D-48:** ADRs use the next free numbers after Phase 4's ADR-26..30, never ADR-25:
  - (a) checkpoint 1.1, the factory, extraction-grouped multi-part bags and the contract-order bag key;
  - (b) `cv-split/1.0` repeated site/patient CV, the content-keyed test lock, the run manifest and the
    pre-registration template;
  - (c) the GPU lease, Ollama unload, two-stage headroom check, repo-rooted paths and the shared CLI
    exit-code table (5 = `gpu_busy`).

  Doc updates:
  - `docs/ARCHITECTURE.md`: modules, plus on-disk `data/jobs/gpu.lock{,.json}`,
    `data/eval_locks/<task>/<sha>.json` and `experiments/runs/<run>/run_manifest.json`;
  - `docs/DEV_GUIDE.md`: the D-01/D-04 `WSI_*` variables, `gpu_lease status`, `test_lock status`, the
    exit-code table;
  - `docs/TODO.md`; `AGENTS.md` (counts, plus the rules "paths come from WSI_* or the repo root" and
    "every GPU consumer holds the lease");
  - `experiments/README.md`: the new `train_mil` keys and flags.

  `.env.example` needs no change, because the variables are optional.

### Claude's Discretion
- Helper decomposition inside `splits.py` (for example a shared `_stratified_holdout`), as long as the
  pinned single-split assignments do not change.
- Greedy tie-break details for site assignment, as long as they are seeded, deterministic and documented.
- Poll intervals, log wording, `FakeOllama` internals, and the vectorisation of the exact permutation
  enumeration.
- Whether `hardware_snapshot` records `torch.version.cuda` when torch is already imported. It never imports
  torch.
- The wording of NOTE and stderr messages, which never contain paths or raw patient ids.

</decisions>

<plan_breakdown>
## Plan Breakdown

`REPO="/media/Data/MyDocuments/D/Lecture/SE374_ComputerVisionInMedical/02. project/wsi-cancer-subtyping"`
(always quoted). Waves are per plan (R-37).

| Plan | Wave | depends_on |
|---|---|---|
| 05-01 | 1 | none (no Phase 4 code) |
| 05-02 | 1 | 04-02 |
| 05-04 | 1 | 04-01 (04-03's model pull is needed only for task 13) |
| 05-03 | 2 | 05-01, 05-02, 05-04 |

The wave-1 plans own disjoint files:
- 05-01 owns `tasks/*`.
- 05-02 owns `models/*`, `training/bag_dataset.py`, `inference/{results,pipeline}.py` and
  `src/ai/tests/test_inference.py`.
- 05-04 owns `runtime/*`, `evaluation/*`, `features/feature_store.py`, `workers/analysis_worker.py`,
  `experiments/prepare_features.py`, `experiments/benchmarks/*`, `experiments/configs/eval_protocol.yaml`,
  `src/ai/pyproject.toml`, all three `conftest.py` files, `src/backend/tests/test_repo_hygiene.py` and
  `src/frontend/tests/browser/global.setup.ts`.
- 05-03 alone edits `training/trainer.py`, `experiments/train_mil.py` and the docs.

### 05-01: CV splits and label contracts
- **Objective:** site- and fold-aware labels, patient keys and task `extra`, plus leakage-safe repeated CV
  with a canonical `cv_split.json`.
- **Requirements:** CV-01, CV-02, CV-03 (R-27).
- **Files:** modify `src/ai/wsi_ai/tasks/{task_config,labels,splits,__init__}.py`. Create
  `src/ai/tests/test_labels_sites_folds.py` and `src/ai/tests/test_cv_splits.py`.
- **Tasks:**
  1. Before any edit, add `test_cv_splits.py::test_make_split_assignments_pinned`: the sha256 of the
     `SplitConfig(seed=5)` partition lists on the 40-patient fixture shape of `test_training.py:65-82`.
     Verify it is green on unmodified code.
  2. `task_config.py`: D-06 enum, D-08, D-09. Verify with the new tests and
     `tests/test_tasks_and_splits.py`.
  3. `labels.py`: D-05, D-06, D-07. Verify the same way.
  4. `splits.py`: D-10..D-16. Verify with `test_cv_splits.py`.
  5. Torch-free import check (below).
- **Tests.** `test_labels_sites_folds.py` (≥ 12):
  - `test_site_and_fold_first_class_columns_not_in_extra`;
  - `test_one_site_per_patient_enforced`;
  - `test_site_required_when_grouping_site`;
  - `test_fold_integer_range_and_empty_on_test_rows`;
  - `test_fold_consistent_within_patient`;
  - `test_patient_key_literal_and_pattern` (the D-07 pin);
  - `test_patient_key_rejects_bad_inputs`;
  - `test_label_conflict_warning_lists_patient_keys_not_ids` (the raw id "SYNPAT-0007" is absent);
  - `test_task_to_dict_emits_extra_json_safe` (date → ISO);
  - `test_task_from_dict_roundtrip_and_duplicate_key_rejected`;
  - `test_public_task_dict_strips_nested_paths` (the DATASET §8.2 YAML shape → basenames only);
  - `test_grouping_site_enum_and_group_id`.
- **Tests.** `test_cv_splits.py` (≥ 22). The synthetic cohort has 12 sites × 5 patients per class, with
  one site a whole predefined test site, plus a patient-only variant:
  - `test_make_split_assignments_pinned`;
  - `test_patient_grouped_5x3_every_dev_slide_val_once`;
  - `test_site_grouped_no_site_or_patient_leakage`;
  - `test_inner_split_patient_grouped_subset_of_outer_train`;
  - `test_seeds_repeat_and_unit_rule` (repeat seeds 1337/1338/1339; unit 1337+100r+k);
  - `test_deterministic_same_config_same_split`;
  - `test_missing_class_fails_by_default_and_warns_when_configured`;
  - `test_balance_tolerances_raise`;
  - `test_stratified_group_test_carveout_disjoint`;
  - `test_predefined_without_test_rows_raises`;
  - `test_site_preserved_kfold_reads_fold_and_rejects_split_site`;
  - `test_site_preserved_kfold_extra_column_fold_r1`;
  - `test_mixed_fold_columns_and_assigned_repeats` (`("fold", None, None)`);
  - `test_manual_patient_leak_detected_under_site_grouping`;
  - `test_cv_split_json_canonical_and_test_identity`: bytes stable across writes; no timestamp key;
    `test.slide_ids_sha256 == test_set_sha256(test.slide_ids)`; `patient_keys` only; a raw `patient_id`
    in `extra` → `CVSplitError`;
  - `test_write_refuses_overwrite_and_load_verifies_dataset_sha`.
  - **Cross-phase acceptance (XR-02, R-41).** A second fixture has the Phase 6 shape: 12 dev sites plus 2
    whole test sites, 5 patients per class per site, and a CSV `fold` column for repeat 0 only (no
    `fold_r*`). It is used by:
    - `test_r41_call_shape_15_outer_folds_one_refit_one_test_hash`: the exact R-41 literal
      `make_cv_split(full_dataset, CVConfig(grouping="site", n_folds=5, n_repeats=3, fold_columns=("fold", None, None), inner_val_fraction=0.15, seed=1337, fold_class_balance_tolerance=2, fold_size_tolerance=0.25))`
      gives `len(split.folds) == 15`, exactly one `refit` (seed 1337), repeat seeds 1337/1338/1339, unit
      seeds `1337+100r+k`, `fold_source` `column:fold` for r = 0 and `assigned` otherwise, and
      `split.test_set_sha256 == test_set_sha256(<rows with split == test>)`. It also asserts
      `SITE_CV_5X3 == <that literal>`;
    - `test_patient_sensitivity_config_explicit_same_test_ids`: `PATIENT_SENSITIVITY_CV_5X3` differs from
      `SITE_CV_5X3` only in `grouping="patient"`, `test_strategy="predefined"` and `fold_columns=None`.
      Its split has 15 patient-disjoint folds, the **same** `test_set_sha256` as the main split, and at
      least one repeat-0 val fold that differs from the site-preserved one;
    - `test_freeze_verify_byte_identical`: two `write_cv_split` calls on separately built splits, in two
      subprocesses with different `PYTHONHASHSEED`, give identical bytes and `.sha256` sidecars, both
      equal to `cv_split_canonical_bytes(...)`. `load_cv_split` → re-serialise → the same bytes;
    - `test_extra_roundtrip_through_owner_schema`: Phase 7's extras (`cohort_id`, `label_csv_sha256`,
      `eval_protocol_sha256`, `cohort_extractions_sha256`, `repeat_index_base`, `extraction_ids`) sit
      under `extra` only, with no new top-level keys, and come back as `split.extra`;
    - `test_legacy_cvconfig_field_names_rejected`: `strategy=`, `fold_column=` and `inner_fraction=` →
      `TypeError`; the same keys in `from_dict` → `CVSplitError` naming `fold_columns` /
      `inner_val_fraction`;
    - `test_from_protocol_cv_maps_template_keys` (a literal D-37 `cv` mapping → `SITE_CV_5X3`; with
      `sensitivity=True` → `PATIENT_SENSITIVITY_CV_5X3`).
- **Verify:**
  - `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest tests/test_labels_sites_folds.py tests/test_cv_splits.py tests/test_tasks_and_splits.py tests/test_training.py -q`
  - `cd "$REPO/src/ai" && ../backend/.venv/bin/python -c "import sys, wsi_ai.tasks.splits, wsi_ai.tasks.labels; assert 'torch' not in sys.modules"`
  - `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest -q`
- **Done when:** both new files are green; the existing `test_tasks_and_splits.py` (27) and
  `test_training.py` stay green; no Phase 5 output path holds a raw patient id.
- **Wave:** 1 · **depends_on:** none.

### 05-02: Checkpoint 1.1, factory, multi-part bags, compatibility, regression pins
- **Objective:** a 1.0 and a 1.1 (multi-encoder) checkpoint both load through the factory; bags combine
  parts of one extraction only; the old IDs are pinned.
- **Requirements:** CTR-01, CTR-02, CTR-03, CTR-04 (R-06, R-07, R-08).
- **Files:**
  - Create: `src/ai/wsi_ai/models/factory.py`; tests `src/ai/tests/{test_checkpoint_v11,test_multipart_bags,test_contract_regression_pins}.py`.
  - Modify: `src/ai/wsi_ai/models/{checkpoint,__init__}.py`, `src/ai/wsi_ai/training/bag_dataset.py`,
    `src/ai/wsi_ai/inference/{results,pipeline}.py`, `src/ai/tests/test_inference.py` (one added test).
- **Tasks:**
  1. Write the pin tests (D-26) first; the fingerprint, feature-id and inference-id pins pass on
     unmodified code.
  2. Factory plus `load_checkpoint` dispatch (D-19). Verify `test_abmil_and_checkpoint.py` (38) stays green.
  3. Contract 1.1 (D-17, D-18).
  4. `check_features_compatibility` and `cross_part_problems` (D-23).
  5. `bag_feature_key` (D-24).
  6. Bags (D-20..D-22). Verify `test_training.py` stays green.
  7. Pipeline guard (D-25). Verify `test_inference.py` (11) stays green.
  8. Full suites.
- **Tests.** `test_checkpoint_v11.py` (≥ 16):
  - `test_v10_literal_fixture_loads_validates_and_serialises_without_new_keys`;
  - `test_v11_single_part_roundtrip_normalised_encoders`;
  - `test_v11_two_part_abmil_loads_through_factory` (in_dim 16+8);
  - `test_v11_encoder_must_equal_encoders0`;
  - `test_v11_dims_must_sum_to_embedding_dim`;
  - `test_v11_roles_unique_and_patterned`;
  - `test_calibration_block_validated` (T ≤ 0 or NaN rejected; method temperature);
  - `test_calibration_or_encoders_rejected_in_v10`;
  - `test_training_cv_requires_split_sha`;
  - `test_unknown_format_version_rejected` ("1.2");
  - `test_summary_encoder_ids_format_calibrated`;
  - `test_build_model_abmil_and_unknown_architecture_error`;
  - `test_register_architecture_lazy_and_conflict`;
  - `test_supported_architectures_all_registered`;
  - `test_load_checkpoint_keeps_architecture_mismatch_message`;
  - `test_contract_and_factory_import_without_torch` (subprocess).
- **Tests.** `test_multipart_bags.py` (≥ 8):
  - `test_single_selector_behaviour_unchanged`;
  - `test_single_part_bag_byte_identical_to_phase3_subsample`;
  - `test_two_part_bag_concat_order_and_shared_keep` (column 0 of both parts encodes the row index);
  - `test_incomplete_newer_extraction_skipped_for_complete_older`;
  - `test_parts_from_different_extractions_never_combined`;
  - `test_extraction_pin_filters_candidates`;
  - `test_check_features_compatibility_multi_part_and_cross_part_errors`;
  - `test_single_part_wrapper_messages_unchanged`.
- **Tests.** `test_contract_regression_pins.py` (≥ 7):
  - `test_resnet_preprocessing_fingerprint_pinned`;
  - `test_cmu1_feature_id_from_literal_identity`;
  - `test_cmu1_feature_id_real_cache` (skip-guarded);
  - `test_single_encoder_inference_id_unchanged`;
  - `test_bag_feature_key_contract_order_and_validation`: a two-part key gives a distinct, deterministic
    `inf_` id, order matters, and duplicate or invalid ids are rejected;
  - `test_versions_not_bumped`;
  - `test_identity_dataclass_fields_pinned`.
  - `test_inference.py` also gains `::test_multi_encoder_contract_refused_before_extraction`.
- **Verify:**
  - `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest tests/test_checkpoint_v11.py tests/test_multipart_bags.py tests/test_contract_regression_pins.py tests/test_abmil_and_checkpoint.py tests/test_training.py tests/test_inference.py -q`
  - `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest -q`
  - `cd "$REPO/src/backend" && .venv/bin/python -m pytest -q` (the API import guard `test_analysis_api.py:178-196` stays green)
  - `cd "$REPO/experiments" && ../src/backend/.venv/bin/python -m pytest tests -q`
- **Done when:** all green; `train_mil.py` output (unmodified) is a valid 1.1 contract with
  `encoders[0].role == "primary"`; the pins hold.
- **Wave:** 1 · **depends_on:** 04-02 (the pins re-assert the extraction-ID invariance 04-02 guarantees and
  load a manifest through the loader 04-02 edits).

### 05-04: Evaluation library, pre-registration, run manifest, test lock, GPU lease
- **Objective:** the one statistics/calibration implementation; run manifests and a content-keyed test
  lock; the pre-registration template; the GPU lease with Ollama unload and two-stage headroom, wired
  into workers and CLIs and verified live.
- **Requirements:** EVL-01, EVL-02, EVL-03, RUN-01 (R-02, R-25, R-26, R-36).
- **Files:**
  - Create:
    - `src/ai/wsi_ai/runtime/{paths,filelock,gpu_lease,gpu_session}.py`;
    - `src/ai/wsi_ai/evaluation/{calibration,uncertainty,stats,protocol,run_manifest,test_lock}.py`;
    - `experiments/configs/eval_protocol.yaml`, `experiments/benchmarks/gpu_lease_live_check.py`,
      `experiments/benchmarks/gpu_lease_live.json` (task 13), `src/ai/tests/fake_ollama.py`,
      `experiments/tests/conftest.py`;
    - tests (below), `src/backend/tests/test_paths_parity.py`, `experiments/tests/test_gpu_lease_cli.py`.
  - Modify:
    - `src/ai/wsi_ai/evaluation/{metrics,__init__}.py`, `src/ai/wsi_ai/runtime/{device,__init__}.py`,
      `src/ai/wsi_ai/features/feature_store.py`, `src/ai/wsi_ai/workers/analysis_worker.py`;
    - `experiments/prepare_features.py`, `experiments/benchmarks/benchmark_feature_extraction.py`;
    - `src/ai/pyproject.toml` (core `scipy>=1.11`; it is already installed at 1.18.1);
    - `src/ai/tests/conftest.py`, `src/backend/tests/conftest.py`,
      `src/frontend/tests/browser/global.setup.ts` (one env line, D-04);
    - `src/backend/tests/test_repo_hygiene.py` (Phase 4): add `data/eval_locks/t/x.json` and
      `data/jobs/gpu.lock.json` to the ignored cases.
- **Tasks:**
  1. `paths.py` (including `splits_dir`, `resolve_run_dir` and the `--json` probe; this plan alone creates
     the file, R-42) + D-04 fixtures + the D-03 parity matrix. Verify: `test_runtime_paths.py`,
     `test_paths_parity.py`.
  2. `filelock.py`; `_FileLock` becomes a subclass. Verify: `test_feature_cache_and_extraction.py` (19)
     stays green.
  3. `metrics` additions, `calibration`, `uncertainty`, `stats`. Verify with the hand-value tests.
  4. `protocol.py` + template. Verify: `test_eval_protocol_template.py`.
  5. `run_manifest.py`. Verify: `test_run_manifest.py`.
  6. `test_lock.py`. Verify: `test_test_lock.py`.
  7. `gpu_lease.py` + `fake_ollama.py`. Verify: `test_gpu_lease.py`.
  8. `device.py` post-init policy + `gpu_session.py`. Verify: `test_device_headroom.py`,
     `test_gpu_session.py`, and the existing `test_metrics_and_device.py` (13).
  9. Worker wiring + the D-49 jobs-dir guard. Verify: `test_worker_gpu_arbitration.py` and the existing
     `test_worker.py` (11).
  10. CLI wiring for `prepare_features` and the benchmark. Verify: `test_gpu_lease_cli.py` and the
      existing experiments tests.
  11. Hygiene cases + pyproject. Verify: `git check-ignore`.
  12. Full suites.
  13. **User-approved live run (RUN-01 R):** D-47 with a pulled model. Verify: `passed: true` in the JSON,
      which is committed, and the closed-schema / no-internal-ID check (R-43) passes.
- **Tests (hand values from `<specifics>`):**
  - `test_eval_metrics_ext.py` (≥ 8): `test_balanced_accuracy_hand`, `test_average_precision_stepwise_hand`,
    `test_average_precision_ties_grouped`, `test_brier_binary_and_multiclass`, `test_nll_hand_and_clipping`,
    `test_nll_from_logits_matches_probs`, `test_classification_metrics_additive_keys`,
    `test_undefined_returns_none_with_reason`.
  - `test_calibration.py` (≥ 7): `test_ece_equal_width_hand`, `test_ece_equal_mass_hand`,
    `test_reliability_bins_counts_sum_to_n`, `test_fit_temperature_recovers_planted_T`
    (2.5 ± 0.2, n = 4000, seed 7), `test_temperature_bounds_flag`, `test_apply_temperature_keeps_argmax`,
    `test_calibration_import_without_torch`.
  - `test_uncertainty.py` (≥ 7): `test_wilson_27_of_30`, `test_wilson_edges_and_zero_n`,
    `test_patient_cluster_bootstrap_deterministic`, `test_stratified_keeps_both_classes`,
    `test_clusters_move_together`, `test_undefined_resamples_counted`, `test_to_dict_keys`.
  - `test_stats.py` (≥ 18):
    - `test_corrected_ttest_hand_example`, `test_correction_factor_j15`,
      `test_corrected_ttest_zero_variance_and_j1_undefined`, `test_corrected_cv_mean_ci_hand`;
    - `test_holm_textbook`, `test_holm_none_passthrough_and_monotone`;
    - `test_permutation_exact_n3`, `test_permutation_switches_to_mc_above_16`,
      `test_permutation_mc_matches_bruteforce_n20`, `test_permutation_mc_p_never_zero`;
    - `test_mcnemar_exact_values`, `test_mcnemar_no_discordant_undefined`, `test_dz_hand`,
      `test_win_tie_loss_tolerance`, `test_welch_hand`, `test_cohens_d_pooled_hand`,
      `test_paper_style_label`;
    - `test_cluster_bootstrap_indices_order_independent_and_strata_constant`.
  - `test_eval_protocol_template.py` (≥ 4): `test_template_validates_as_template` (`require_frozen=False`),
    `test_default_load_refuses_template_and_reports_missing_keys`,
    `test_template_values_match_R10_R11_evaluation`, `test_protocol_sha_is_file_bytes`.
  - `test_run_manifest.py` (≥ 7): `test_make_run_id_format`, `test_required_fields_and_protocol_sha`,
    `test_honesty_level_validated`, `test_absolute_paths_refused`, `test_run_dir_outside_runs_refused`,
    `test_extra_merged_without_collision`, `test_snapshot_imports_no_torch`.
  - `test_test_lock.py` (≥ 16):
    - `test_first_synthetic_access_granted`, `test_same_subject_idempotent`,
      `test_new_subject_refused_without_reason`, `test_new_access_with_reason_counts_two`,
      `test_short_reason_refused`, `test_real_first_access_requires_confirmation`;
    - `test_lock_path_and_key_validation`, `test_subject_sha_matches_phase16_definition`,
      `test_refusals_logged`, `test_concurrent_acquirers_no_lost_update` (2 processes),
      `test_access_record_has_no_absolute_path`, `test_status_cli_json`,
      `test_grant_and_access_record_carry_task_id_and_test_set_sha256` (both fields are present in the
      grant and in `test/test_access.json`, equal to the lock key, for new and idempotent grants; 16 D-07);
    - **cross-phase acceptance (XR-01, R-41).** These use hand-written `cv-split/1.0` dicts, so 05-04
      stays independent of 05-01:
      - `test_lock_key_invariant_to_dev_folds_and_serialisation`: split dicts A and B have the same
        `test.slide_ids` but different dev folds and repeat seeds; C is A re-serialised with another key
        order and indent. Their file shas all differ, yet `TestLock.from_cv_split_dict` gives one `path`.
        After one access through A, the counts read through B and C are 1. No lock file is named after a
        file sha;
      - `test_new_checkpoint_set_same_test_ids_refused_without_reason`: access 1 is checkpoint set S1
        through A. Checkpoint set S2 through B (same test ids, new dev folds) →
        `TestAccessRefused(reason_code="new_test_access_requires_reason")`, the count stays 1 and a refusal
        is logged. With `new_access=True` and a ≥ 10-character reason → the count is 2 and the reason is
        recorded;
      - `test_from_cv_split_dict_rejects_mismatched_or_foreign_schema` (a recorded
        `slide_ids_sha256` ≠ the recomputed one, or a schema ≠ `cv-split/1.0` → `ValueError`).
  - `test_runtime_paths.py` (≥ 10): `test_repo_root_detected`, `test_env_absolute_override`,
    `test_relative_env_rejected`, `test_cwd_independent`, `test_gpu_lock_path_default_and_explicit`,
    `test_assert_run_dir_allowed_inside_outside_symlink`, `test_relative_to_repo`,
    `test_splits_dir_default_and_override`, `test_resolve_run_dir_id_path_direct_child_only`,
    `test_paths_cli_json_and_relative_exit_2`.
  - `test_stats.py` also gains `test_monte_carlo_p_value_plus_one_and_alternatives` (obs 3.0, null
    [1, 2, 3, 4] → p = 3/5 for `greater`; B = 0 → `None` + reason).
  - `test_worker_gpu_arbitration.py` also gains `test_worker_jobs_dir_guard` (D-49): with
    `WSI_JOBS_DIR` unset and a DB outside `jobs_dir()` → the job fails `path_config` and the lease is
    never acquired; with a relative `WSI_JOBS_DIR` → `path_config`; with an absolute one → it runs.
  - `experiments/tests/test_gpu_lease_cli.py` also gains
    `test_gpu_lease_live_payload_closed_schema_no_internal_ids`: a synthetic payload built by the D-47
    writer has exactly the D-47 keys, and an injected `job_…`/`slide_…` value or an extra key is refused
    before writing. It also gains `test_gpu_lease_live_json_public`, the committed file under
    `scan_public_payload(..., forbid_internal_ids=True)`, which skips until `wsi_ai.privacy` exists (R-43).
  - `test_gpu_lease.py` (≥ 16):
    - `test_acquire_release_sidecar_schema`, `test_second_lease_same_process_times_out_with_holder`,
      `test_lock_released_on_process_kill`, `test_read_holder_ignores_dead_pid`,
      `test_read_holder_never_probes_flock`, `test_on_wait_called_while_waiting`,
      `test_update_holder_progress`, `test_relative_lock_path_rejected`;
    - `test_unload_unloads_all_and_polls`, `test_unload_unreachable_no_error`,
      `test_unload_timeout_raises_gpu_busy`, `test_resolve_ollama_host_loopback_only`;
    - `test_headroom_ok_retry_and_fail`, `test_headroom_unmeasured_no_error`,
      `test_cuda_visible_devices_mapping`, `test_lease_required_matrix`;
    - plus `test_gpu_lease_module_stdlib_only` (subprocess).
  - `test_gpu_session.py` (≥ 7): `test_order_lease_unload_headroom_policy`,
    `test_off_with_cuda_rejected`, `test_off_with_cpu_no_lease`, `test_auto_cpu_no_lease`,
    `test_on_cpu_leases_and_unloads_without_headroom`, `test_policy_restored_and_lease_released_on_error`,
    `test_cli_arguments`.
  - `test_device_headroom.py` (≥ 4, monkeypatched `mem_get_info`/`memory_reserved`):
    `test_verify_cuda_headroom_raises`, `test_policy_applies_only_before_first_allocation`,
    `test_cpu_unaffected`, `test_auto_without_cuda_keeps_fallback_reason`.
  - `test_worker_gpu_arbitration.py` (≥ 5): `test_worker_holds_lease_during_runner`,
    `test_worker_gpu_busy_when_lease_held`, `test_worker_unloads_ollama_before_runner` (FakeOllama order),
    `test_worker_headroom_failure_never_runs_on_cpu`, `test_classify_error_gpu_busy`.
  - `test_paths_parity.py` (≥ 18 parametrised cells: 3 Phase 5 consumers × 3 value kinds × 2 CWDs), in
    the backend suite, per D-03 (XR-08, R-42), plus `test_single_gpu_lock_per_value_kind`. Phases 11 and
    12 append their rows.
  - `experiments/tests/test_gpu_lease_cli.py` (≥ 2): `test_prepare_features_gpu_busy_exit_5`,
    `test_prepare_features_lease_off_with_cuda_exit_2`.
- **Verify:**
  - `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest -q`
  - `cd "$REPO/src/backend" && .venv/bin/python -m pytest -q`
  - `cd "$REPO/experiments" && ../src/backend/.venv/bin/python -m pytest tests -q`
  - `cd "$REPO/src/ai" && ../backend/.venv/bin/python -c "import sys, wsi_ai.runtime.gpu_lease, wsi_ai.runtime.paths, wsi_ai.evaluation.stats, wsi_ai.evaluation.test_lock, wsi_ai.evaluation.run_manifest, wsi_ai.evaluation.protocol, wsi_ai.workers.analysis_worker; assert 'torch' not in sys.modules"`
  - `cd "$REPO" && git check-ignore -q data/eval_locks/t/x.json && git check-ignore -q data/jobs/gpu.lock.json && src/backend/.venv/bin/python -m wsi_ai.runtime.gpu_lease status`
  - `cd "$REPO" && src/backend/.venv/bin/python experiments/benchmarks/gpu_lease_live_check.py --model qwen2.5:7b-instruct-q4_K_M --out experiments/benchmarks/gpu_lease_live.json` (task 13)
- **Done when:**
  - every listed test is green and the existing suites are unchanged in outcome;
  - `gpu_lease_live.json` has `passed: true`, or RUN-01 is reported as I+S with the blocking reason
    recorded (never rounded up).
- **Wave:** 1 · **depends_on:** 04-01 (task 13 also needs the 04-03 user pull, or any installed model
  passed via `--model`).

### 05-03: Trainer, paper defaults, run_training seam, train_mil on the contracts; docs
- **Objective:** the paper's scheduler and early-stopping recipe on factory-built models, the reusable
  training seam, and `train_mil.py` using the 1.1 contract, the test lock, the run manifest and the lease.
- **Requirements:** TRN-01. Wiring evidence for CV-02 (task `extra` in checkpoints), EVL-02, EVL-03 and
  RUN-01 (CLI).
- **Files:**
  - Create: `src/ai/wsi_ai/training/runner.py`, `experiments/configs/train_paper_defaults.yaml`;
    tests `src/ai/tests/{test_trainer_scheduler,test_training_runner}.py`,
    `experiments/tests/test_train_mil_contracts.py`.
  - Modify: `src/ai/wsi_ai/training/{trainer,__init__}.py`, `experiments/train_mil.py`,
    `experiments/configs/train_abmil.yaml` (comments documenting the optional keys only), the D-48 docs.
- **Tasks:**
  1. On unmodified `trainer.py`, record the default-config history (seed 4, 3 epochs, cpu, the
     `test_training.py:143-152` setup) as literals in `test_default_config_history_unchanged`.
  2. `LRSchedulerConfig` / `TrainingConfig` (D-27).
  3. `train_mil` changes (D-28). Verify: `test_training.py` (6) + the new tests.
  4. Paper defaults YAML + loader (D-29).
  5. `runner.py` (D-30).
  6. `train_mil.py` (D-31, D-43, D-46). Verify: the existing experiments tests.
  7. New experiments tests.
  8. Docs + ADRs + counts (D-48).
  9. Full suites.
- **Tests.** `test_trainer_scheduler.py` (≥ 10):
  - `test_default_config_history_unchanged`;
  - `test_reduce_on_plateau_halves_lr_after_patience` (scripted val losses 1.0, 0.9, 0.95, 0.96, 0.97 →
    epoch 6 lr = lr0/2);
  - `test_min_lr_floor`, `test_val_loss_selection_restores_best_state`,
    `test_early_stopping_patience_on_val_loss`;
  - `test_grad_accum_step_count` (10 bags, k = 4 → 3 steps per epoch);
  - `test_scheduler_config_coercion_mapping_string_none`, `test_invalid_scheduler_rejected`;
  - `test_evaluate_bags_returns_logits_consistent_with_probabilities`;
  - `test_history_has_lr_epoch_and_load_seconds`.
- **Tests.** `test_training_runner.py` (≥ 10):
  - `test_run_training_single_part_contract_11`;
  - `test_two_part_bag_training_with_plateau_and_val_loss_stop` (success criterion 3);
  - `test_seed_and_lr_override`, `test_training_meta_cv_merged_and_validated`;
  - `test_public_task_block_no_paths`, `test_missing_features_message_kept`;
  - `test_paper_defaults_yaml_encodes_R11_and_requires_lr`;
  - **cross-phase acceptance (XR-03, R-41):**
    - `test_consumer_context_subclass_runs_through_run_training`. A test-local
      `class _CVLike(TrainingContext)` has exactly Phase 7's added fields (`cfg`, `test_ids`,
      `test_policy`, `lease`) and a `model_config` property returning `model_overrides`. Run through
      `run_training` with `val_ids` = an inner split, it gives:
      - `contract.model_config == {in_dim, num_classes, **model_overrides}` (the effective parameters),
        and the trained module's hidden size matches;
      - every prediction row carries `logits` consistent with `probabilities`;
      - every history row carries `lr`, `epoch_seconds` and `load_seconds`;
      - a newer, non-pinned cache for one slide is ignored in favour of `extraction_ids[slide]` (the
        extraction pin);
      - a pin with no matching cache → the missing-features error;
    - `test_variant_overrides_only` (a Phase 9-style variant): changing only `architecture` (registered
      test architecture), `selectors` (two parts), `model_overrides` and `encoder_roles` changes the 1.1
      contract (`encoders[].role`, `model_config`) through the **same** `run_training`, with no other code
      path;
    - `test_template_cv_block_equals_r41_configs` (the committed `eval_protocol.yaml` `cv` block →
      `CVConfig.from_protocol_cv` == `SITE_CV_5X3`; `sensitivity=True` →
      `PATIENT_SENSITIVITY_CV_5X3`).
- **Tests.** `test_train_mil_contracts.py` (≥ 10):
  - `test_second_test_access_refused_exit_4` (a new seed → a new checkpoint sha);
  - `test_new_test_access_with_reason_counts_two`;
  - `test_real_provenance_first_access_needs_confirmation`;
  - `test_run_manifest_written_with_protocol_sha_and_access_count`;
  - `test_report_task_extra_sanitised_and_no_raw_patient_ids`;
  - `test_run_dir_outside_runs_exit_2`, `test_lease_off_with_cuda_exit_2`;
  - `test_gpu_busy_exit_5` and `test_missing_features_exit_6` (XR-12): a held lease → exit 5 with stderr
    `{"error": "gpu_busy", "reason": "lease_timeout"}`, and `report.json` is not written with a CPU
    device. A missing cache → exit 6 with `{"error": "missing_features"}`. The two error codes differ,
    and neither run trains on CPU;
  - `test_paper_defaults_config_scheduler_logged`;
  - `test_two_encoder_config_contract_11_registers`.
- **Verify:**
  - `cd "$REPO/src/ai" && ../backend/.venv/bin/python -m pytest -q`
  - `cd "$REPO/experiments" && ../src/backend/.venv/bin/python -m pytest tests -q`
  - `cd "$REPO/src/backend" && .venv/bin/python -m pytest -q`
  - `cd "$REPO/src/frontend" && npx vitest run && npx tsc --noEmit && npx vite build && npx playwright test`
- **Done when:**
  - every suite is green; `test_experiment_scripts.py` passes unmodified;
  - docs and ADRs have landed, and `AGENTS.md` records the exact counts.
- **Wave:** 2 · **depends_on:** 05-01, 05-02, 05-04.

</plan_breakdown>

<specifics>
## Specific Ideas

**Paper elements carried** (PAPER §3, §4, §8; R-11, R-24):
- AdamW; ReduceLROnPlateau; early stopping with patience 5 on val loss and restore-best;
  w_c = N/(K·n_c) on the training fold; dropout 0.35; ≤ 100 epochs.
- The paper-style Welch + Holm + Cohen's d statistics are kept as a labelled comparability column.
- Deviations stay documented: lr grid P2, no image augmentation P5, one bag per step R-24, and paired
  corrected statistics instead of Welch.

**Beyond the paper:** corrected repeated-CV inference, permutation tests, cluster bootstrap, calibration
(Brier/ECE/NLL/temperature) and a counted test lock (PAPER §7 admits none of these).

**Measured on 2026-09-29 (read-only):**
- The resnet fingerprint recomputes to `527fffca099d25b1`.
- The CMU-1 cache identity recomputes to `feat_4f087f39734f8c14` (4,524 patches × 1024).
- `compute_inference_id('feat_4f087f39734f8c14', 'pin_abmil_v1', '0'*64)` = `inf_ec4db68eb1718257` with
  pipeline "1.0.0".
- Importing `encoder_specs`, `feature_store` and `inference.results` pulls in numpy but not torch.
- Installed: scipy 1.18.1, numpy 2.5.3, torch 2.14.0+cu130, httpx 0.28.1; pynvml absent;
  `/usr/bin/nvidia-smi` present.
- nvidia-smi: 3450 MiB free of 4096.
- Ollama 0.32.4 is running with no model loaded (`/api/ps` empty). Tags present: Selene-1-Mini (4.9 GB) and
  qwen3:30b; qwen2.5:7b is not pulled yet (Phase 4 user action).
- The resnet weights are installed.

**Hand-computed reference values (use in the tests):**

| Function | Input | Expected |
|---|---|---|
| corrected t | d = [0.01, 0.02, 0.00, 0.03, 0.01], ratio 0.25 | mean 0.014, s² 1.3e-4, t = 1.830417, df 4, p = 0.141159, CI [−0.007236, 0.035236] |
| correction factor | J = 15, ratio 0.25 | 0.316667 |
| Holm | [0.01, 0.04, 0.03, 0.005] | [0.03, 0.06, 0.06, 0.02] |
| permutation exact | d = [1, 2, 3] | p = 0.25 |
| McNemar exact | (6,0) / (5,0) / (3,2) / (10,2) | 0.03125 / 0.0625 / 1.0 / 0.038574 |
| Wilson 95 % | 27/30; 0/10; 10/10 | [0.743789, 0.965400]; [0, 0.277533]; [0.722467, 1.0] |
| Welch / Cohen's d | a = 1..5, b = 2,4,…,10 | t = −1.897367, df 5.882353, p = 0.107531; d = −1.2 |
| d_z | [0.02, 0.01, −0.01, 0.03, 0.00] | 0.632456 |
| AP step-wise | y [1,0,1,0], s [.9,.8,.7,.1]; ties y [1,0], s [.5,.5]; y [0,1,1,0,1], s [.1,.4,.35,.8,.9] | 0.833333; 0.5; 0.805556 |
| Brier | y [0,1], p₁ [.2,.7]; 3-class [[.7,.2,.1],[.1,.3,.6]], y [0,2] | 0.065 (binary); 0.2 (Σ form) |
| NLL / balanced acc | p_true [.8,.6]; y [0,0,0,1] vs pred [0,0,1,1] | 0.366985; 0.833333 |
| ECE | y [0,1,1,0,1,0,1,0], p₁ [.1,.65,.9,.6,.45,.3,.95,.2] | equal-width 10: 0.28125; equal-mass 2: 0.11875; equal-mass 4: 0.28125 |
| patient_key | ("tcga_nsclc_luad_lusc", "TCGA-91-A4BD") | pat_bcd9635319a29fa3 |

**Small-n honesty** (EVALUATION §3.8): these libraries never phrase a result as "better". Wording helpers
belong to Phase 9 (`wording.py`), and this phase supplies the numbers.

</specifics>

<canonical_refs>
## Canonical References

**Downstream agents MUST read these before planning or implementing.**

### Decisions and scope
- `.planning/research/SUMMARY.md`: R-02, R-06, R-07, R-08, R-10, R-11, R-23, R-24, R-25..R-40, and the
  "Contract reconciliation (2026-09-29)" table R-41..R-51, in particular R-41 (Phase 5 contracts are
  authoritative), R-42 (one path module / env policy) and R-43 (no internal IDs in committed JSON). The
  tables win.
- `.planning/reviews/2026-09-29-cross-phase/{REVIEWS,ADJUDICATION}.md`, `findings.json` (XR-01, XR-02,
  XR-03, XR-08, XR-12 mechanism/acceptance) and `.planning/phases/05-training-evaluation-contracts/05-REVIEWS.md`.
- `.planning/ROADMAP.md` §Phase 5 (goal, success criteria 1–4, plans 05-01..05-04), and the
  §Phases 6–9, 14, 16, 17 interfaces.
- `.planning/REQUIREMENTS.md`: CV-01..03, CTR-01..04, TRN-01, EVL-01..03, RUN-01 (the amended CV-02,
  EVL-01 and RUN-01).
- `.planning/PROJECT.md` §Constraints; `AGENTS.md`; `CLAUDE.md`.

### Research
- `.planning/research/CODEBASE-INTEGRATION.md`: §1 (invariants), §2.1–2.3 (tasks, training, models),
  §2.5 (inference IDs), §4.3 (arbitration), §5 (compatibility risks).
- `.planning/research/EVALUATION.md` §3.2–3.8 (split, test lock, metrics, bootstrap, calibration,
  statistics, small-n), §7 (run artefacts), §8 (acceptance), §10 (evaluation foundations).
- `.planning/research/VISION.md` §5.3 (contract 1.1), §8 (training config).
- `.planning/research/DATASET.md` §3.4 (site-aware design), §8 (label CSV and task YAML shape).
- `.planning/research/PAPER.md` §3, §4, §8.

### Consumer contexts (exist; symbol names here win over their "expected" names)
- `.planning/phases/06-tcga-nsclc-cohort-acquisition-qc/06-CONTEXT.md` (site/fold columns, no `fold_r*`).
- `.planning/phases/07-baseline-mil-on-real-data-first-real-checkpoint/07-CONTEXT.md` D-02, D-03, D-06,
  D-11, D-13..D-21, D-29.
- `.planning/phases/08-dual-path-encoders-cohort-features/08-CONTEXT.md` D-01, D-27, D-33.
- `.planning/phases/09-agdpf-wsi-fusion-model-table-5-ablation/09-CONTEXT.md` D-02, D-13..D-19, D-25,
  D-29, D-32.
- `.planning/phases/10-explainability-screening-output-ui/10-CONTEXT.md` D-47..D-49.
- `.planning/phases/11-knowledge-base-corpus-kg/11-CONTEXT.md` (extends `paths.py` after 05-04 with the
  knowledge helpers under the absolute-only policy, R-42; appends its parity row).
- `.planning/phases/12-graphrag-retrieval/12-CONTEXT.md` (the CLI lease; appends the `RetrievalSettings`
  parity row).
- `.planning/phases/13-grounded-generation-safety-engine/13-CONTEXT.md` D-12, D-61.
- `.planning/phases/14-assistant-service-integration/14-CONTEXT.md` D-01/D-02 (the lease API table),
  D-10..D-17.
- `.planning/phases/16-vision-held-out-evaluation/16-CONTEXT.md` D-06, D-07, D-15, D-16, D-29.
- `.planning/phases/17-rag-safety-systems-evaluation/17-CONTEXT.md` D-06..D-10, D-32.
- `.planning/phases/{07,08,09,16,17}-*/*-REVIEW-ISSUES.json` (Phase 5-related items resolved above).

### Existing docs
- `docs/DECISIONS.md` ADR-17..24; `docs/ARCHITECTURE.md`; `docs/DEV_GUIDE.md`; `docs/TODO.md`;
  `experiments/README.md`.

### Created by earlier phases (must exist before the dependent task)
- Phase 4: the `.gitignore` `data/*` rule, `src/backend/tests/test_repo_hygiene.py`, ADR-26..30,
  `experiments/benchmarks/llm_runtime.json`, the pulled Ollama model.

</canonical_refs>

<code_context>
## Existing Code Insights

### Reusable Assets
- **Splitting.**
  - `_stratified_group_split` (`src/ai/wsi_ai/tasks/splits.py:140-196`): seeded per-class permutation over
    majority-label groups; the base for test carve-out, patient fold dealing and inner splits.
  - `assert_no_group_leakage` (`:104-120`); `DatasetSplit.describe` (`:67-86`, which carries no patient ids).
- **Task and labels.**
  - `TaskConfig.from_dict` already collects unknown keys into `extra` (`task_config.py:120-137`), and
    `to_dict` drops them (`:79-92`).
  - `load_labeled_dataset` keeps unknown columns in `extra` (`labels.py:128,183`) and validates required
    columns per grouping (`:118-123`).
- **Trainer.**
  - `train_mil` (`training/trainer.py:97-187`): AdamW `:114`, restore-best `:156-160,173-174`, early stop
    `:168-171`.
  - `SELECTION_METRICS` already has `val_loss` (`:29-33`); class weights = N/(K·n_c) (`:86-94`).
  - `evaluate_bags` (`:190-226`).
- **Bags.** `FeatureSelector.matches` (`bag_dataset.py:47-64`); subsampling from `(seed, epoch, i)`
  (`:161-164`); `list_feature_caches` newest-first (`features/feature_store.py:237-253`).
- **Contracts.**
  - `CheckpointContract.from_dict` ignores unknown keys (`models/checkpoint.py:105-116`).
  - `save_checkpoint` publishes atomically (`:235-260`); `patch_signature` (`:171-172`).
  - `check_patch_compatibility` (`:175-191`).
- **Metrics.** `classification_metrics` / `binary_auroc` (`evaluation/metrics.py:22-88,97-110`), with the
  `None` + reason convention.
- **Identity hashing.** `FeatureCacheIdentity.feature_id` (`feature_store.py:82-84`);
  `PreprocessingConfig.fingerprint` (`features/encoder_specs.py:55-57`).
- **Locking.** `_FileLock` flock + O_EXCL fallback (`feature_store.py:259-296`); `atomic_publish_dir`
  (`imaging/patch_manifest.py:149-157`, which imports numpy, so it is not used by stdlib modules).
- **Device policy.** `resolve_device` refuses silent fallback for explicit cuda (`runtime/device.py:84-85`)
  but calls `get_device_properties` (CUDA init) at `:70-77`, which is why the lease/unload/headroom steps
  must come first. `release_cuda_memory` (`:121-128`).
- **Test fixtures.** `synthetic_cache()` (`experiments/tests/test_experiment_scripts.py:37-56`),
  `write_synthetic_cache` (`src/ai/tests/test_training.py:49-62`), `make_tiny_encoder` and
  `REAL_ENCODER_WEIGHTS_DIR` (`src/ai/tests/conftest.py`).

### Established Patterns
- **One implementation** in `wsi_ai`: experiments are thin argparse CLIs tested through subprocess
  (`test_experiment_scripts.py:32-34`).
- **The API never imports torch** (`src/backend/tests/test_analysis_api.py:178-196`).
  `analysis_worker.py` imports only `job_store` at top level (`:25`), so new imports go inside functions.
- **IDs, not paths.** The checkpoint stores the manifest basename (`train_mil.py:190`, asserted at
  `test_experiment_scripts.py:107`), but `report.json` currently stores `task.to_dict()` with the absolute
  manifest path (`train_mil.py:219`).
- **Honest provenance.** Synthetic checkpoints are hidden and refused (`model_registry.py:69,92-93`;
  `register_model.py:35-37`).
- **Backend settings resolve against CWD** (`app/core/config.py:30,53-57,93-95`), and tests pass tmp dirs
  explicitly (`src/backend/tests/conftest.py:65-73`).
- **Worker errors** are stable codes with user-safe messages (`analysis_worker.py:136-176`); unknown
  exceptions hide details (`src/ai/tests/test_worker.py:127-130`).

### Integration Points
- `experiments/train_mil.py`:
  - the single split `:103-109` and selector `:126-131`;
  - test resolution `:136-139` and evaluation `:175-182` (moved behind the D-43 gate);
  - the contract `:185-212` (becomes 1.1 via the seam; `training.test_metrics` `:208` is dropped);
  - stdout summary `:245-246`.
- `experiments/prepare_features.py:127-130` (`resolve_device` then `load_encoder`: the session opens
  before `:127`) and the slide loop `:134-154` (holder progress).
- `src/ai/wsi_ai/workers/analysis_worker.py`: `main()` `:179-209` (the session wraps `run_job` at `:194`);
  runners `:60-104`, `:107-133`.
- `src/ai/wsi_ai/inference/pipeline.py`: `load_contract` `:87` (D-25 guard) and `compute_inference_id` `:136`.
- `src/backend/app/services/job_service.py:166-171` launches `--db <absolute path>`; `app/main.py:63-66`
  builds the store from `resolved_jobs_dir`.
- `.gitignore:225-232` covers `data/raw/*`, `processed`, `models`, `jobs` and `experiments/runs`. Phase 4's
  `data/*` rule adds `data/eval_locks/`, and `:17` `lib/` is scoped by Phase 4.

</code_context>

<risks>
## Risks

| Risk | Impact | Mitigation | How detected |
|---|---|---|---|
| The 1.1 writer default breaks existing checkpoints or tests | Registry lists models as `invalid` | Normalised `encoders`; 1.0 serialised byte-for-byte; both versions accepted | `test_v10_literal_fixture_…`; the existing 38 checkpoint tests |
| A new dataclass field silently changes feature or inference IDs | Every cache and result orphaned | No new fields; literal pins; field-name pins | `test_contract_regression_pins.py` |
| A split refactor changes existing single-split assignments | Silent protocol drift | Pin before the refactor | `test_make_split_assignments_pinned` |
| Trainer edits change default-config numerics | Phase 3 results irreproducible | Literal history pin; a legacy branch for k = 1 | `test_default_config_history_unchanged` |
| Tests unload a real Ollama model or touch the real `gpu.lock`/locks | Developer disruption; flaky suites | Autouse `_isolate_wsi_env` in all three suites; FakeOllama | Grep for 11434 in tests; `test_runtime_paths` |
| Multi-part rows misaligned across extractions | Wrong fusion inputs (Phase 9) | Extraction grouping; `cross_part_problems`; shared `keep` | `test_parts_from_different_extractions_never_combined` |
| A stale sidecar or PID reuse shows a wrong holder | Misleading status and messages | Live pid + `/proc` start ticks; flock is the truth | `test_read_holder_ignores_dead_pid` |
| nvidia-smi missing or slow | Pre-init check unusable | `measured=False`; the post-init `mem_get_info` gate | `test_headroom_unmeasured_no_error` |
| The post-init check trips on the process's own allocations | False `gpu_busy` mid-run | Checked only while `memory_reserved == 0` | `test_policy_applies_only_before_first_allocation` |
| A legacy `train_mil.py` run consumes the real held-out access | Phase 16 no longer "evaluated once" | Real first access needs `--confirm-test-access`; content-keyed lock; exit 4 on a new subject | `test_real_provenance_first_access_needs_confirmation` |
| A split file carrying test ids is copied into a training run dir | Phase 7/9 test-id scans fail | Consumers record path + sha and never copy (07 D-03e); canonical bytes; no raw patient ids | `test_cv_split_json_canonical_and_test_identity`; Phase 7 scan |
| The lock is keyed by a split-file sha, so a regenerated split resets the count | Test evaluated twice without it being counted | Key = test-set content sha (D-39), identical to 16 D-06 `test_slide_ids_sha256`; consumers use `TestLock.from_cv_split_dict` (R-41) | `test_lock_path_and_key_validation`, `test_lock_key_invariant_to_dev_folds_and_serialisation` |
| A consumer calls `make_cv_split` per repeat, uses the old field names, or writes its own split JSON | TypeError, unintended repeat sets, or pinned hashes that differ between writers | `SITE_CV_5X3` / `PATIENT_SENSITIVITY_CV_5X3`; old names rejected; one serialiser (D-12/D-16, R-41) | `test_r41_call_shape_…`, `test_legacy_cvconfig_field_names_rejected`, `test_freeze_verify_byte_identical` |
| A consumer builds its own runner or context instead of subclassing `TrainingContext` | Two runner implementations; `model_config` ignored | D-30 base-class contract; `model_config` ≡ `model_overrides` | `test_consumer_context_subclass_runs_through_run_training` |
| `paths.py` is created or rewritten by a parallel phase (e.g. Phase 11 before 05-04) | Divergent env policy; two lock files | 05-04 is the only creator; Phase 11 extends after 05-04 (R-42); parity matrix | `test_paths_parity.py`; creating commit is 05-04 |
| Site folds miss a class or are unbalanced | Undefined AUC; biased CV | Within-site balance (R-09); greedy; fail/warn; tolerances | `test_missing_class_…`; `test_balance_tolerances_raise` |
| A statistics error propagates to every later phase | Wrong claims | Hand values; MC vs brute force; scipy only as a cross-check | `test_stats.py` |
| Exact permutation is too slow | Slow tests | n ≤ 16 → 65,536 vectorised sign vectors | Test timing |
| Wave-1 plans edit the same files | Merge conflicts | The file-ownership split in `<plan_breakdown>` | Plan checker |
| The path helper diverges from backend `Settings` (another launch CWD, `.env`-only `WSI_JOBS_DIR`, relative values) | Two lock files → no mutual exclusion | Absolute-only env; backend passes absolute `--db`; D-49 worker guard refuses a divergent jobs dir (`path_config`); parity matrix | `test_paths_parity.py`, `test_worker_jobs_dir_guard` |
| Paper defaults silently use lr 2e-4 | Unregistered hyper-parameter | `required_overrides`, exit 2 | `test_paper_defaults_yaml_encodes_R11_and_requires_lr` |
| A CLI holds the lease for hours | App jobs wait, then fail `gpu_busy` | Documented; holder status CLI; Phase 14 yield | `gpu_lease status` |
| Unloading other apps' Ollama models | User surprise | Warning that names them; `foreign` in the report | Worker log; `UnloadReport` |
| The live check cannot run (no model, no CUDA) | RUN-01 stays I+S | Report the level honestly; `--model` accepts any installed tag | Exit 2 reason in the live-check output |

</risks>

<user_actions>
## User Actions & Approvals

1. **Approve the RUN-01 live check** (05-04 task 13). It loads an Ollama model (≈ 4.7 GB for
   `qwen2.5:7b-instruct-q4_K_M` from Phase 4, or pass any installed tag with `--model`) and runs one short
   CUDA job and one CUDA training run. Close other GPU-heavy apps first. *Default:* run it after
   Phase 4's pull.
2. **No installs or downloads.** scipy is already installed and only gets declared in
   `src/ai/pyproject.toml`; the resnet weights are present.
3. **`.env.example`:** nothing is required. `WSI_JOBS_DIR`, `WSI_EVAL_LOCKS_DIR`,
   `WSI_EXPERIMENTS_RUNS_DIR`, `WSI_OLLAMA_HOST` and `WSI_REPO_ROOT` are optional and documented in
   DEV_GUIDE. If you want them listed, add comments yourself: agents are blocked from that file.
4. **Protocol template:** review `experiments/configs/eval_protocol.yaml` (`status: template`). It is not
   frozen here; Phase 7 freezes it.

</user_actions>

<exit_checklist>
## Exit Checklist

- **CV-01 (I,S):** `test_cv_splits.py::*` green. A synthetic site cohort yields 5 × 3 folds + a test set,
  with patient and site leakage asserted, inner splits patient-grouped, a missing class failing or warning,
  and a canonical `cv_split.json` with `dataset_sha256`, no timestamps and no raw patient ids.
- **CV-02 (I,S):** `test_labels_sites_folds.py::*` green. `site_id`/`fold` are first-class and validated.
  `TaskConfig.to_dict()` emits `extra`, which reaches `checkpoint.json` and `report.json` path-free
  (`test_report_task_extra_sanitised_and_no_raw_patient_ids`). `patient_key` is pinned.
- **CV-03 (I,S):** `test_site_preserved_kfold_*` green (site-disjoint folds asserted).
- **CTR-01 (I,S):** `test_checkpoint_v11.py::*` green. A 1.0 fixture and a 1.1 two-part checkpoint load
  through `build_model`; calibration and `training.cv` are validated.
- **CTR-02 (I,S):** `test_multipart_bags.py::*` green, including single-part byte identity and the shared
  subsample.
- **CTR-03 (I,S; real-cache pin R when the cache is present):** `527fffca099d25b1`,
  `feat_4f087f39734f8c14` and `inf_ec4db68eb1718257` are pinned; `test_contract_regression_pins.py::*` green.
- **CTR-04 (I,S):** multi-part and cross-part compatibility tests green; the one-part wrapper messages are
  unchanged.
- **TRN-01 (I,S):** `test_trainer_scheduler.py::*`, `test_training_runner.py::*` (including the
  two-part plateau + val-loss stop) and `test_paper_defaults_yaml_encodes_R11_and_requires_lr` green.
- **EVL-01 (I,S):** `test_eval_metrics_ext.py`, `test_calibration.py`, `test_uncertainty.py` and
  `test_stats.py` green against the `<specifics>` values; undefined cases return `None` + reason.
- **EVL-02 (I,S):** `test_run_manifest.py`, `test_test_lock.py` and `test_train_mil_contracts.py` green.
  A second access with a new checkpoint exits 4 without `--new-test-access --reason`, and every report
  prints the access count.
- **EVL-03 (I):** the template validates, and its sha appears in every run manifest
  (`test_run_manifest_written_with_protocol_sha_and_access_count`).
- **RUN-01 (I,S,R):** the lease/session/device/worker/CLI tests are green (FakeOllama). R:
  `experiments/benchmarks/gpu_lease_live.json` is committed with `honesty_level: REAL-VERIFIED` and
  `passed: true` — the loaded model was unloaded, or the job failed `gpu_busy`, and no scenario ran on CPU.
  Otherwise RUN-01 is recorded as I+S with the reason.
- **Cross-phase contracts (R-41..R-43; findings XR-01/02/03/08/12).** Each line is proven by the named
  tests:
  - **XR-01 (lock key):** `test_lock_key_invariant_to_dev_folds_and_serialisation` shows that changing
    only dev folds or serialisation leaves the lock path and count unchanged.
    `test_new_checkpoint_set_same_test_ids_refused_without_reason` shows that a new checkpoint set on the
    same test ids is refused without a recorded reason. `test_from_cv_split_dict_rejects_…` and
    `test_grant_and_access_record_carry_task_id_and_test_set_sha256` (the key is recorded in every access
    record, 16 D-07) are also green.
  - **XR-02 (one CV call):** `test_r41_call_shape_15_outer_folds_one_refit_one_test_hash` (15 outer
    folds, one refit split, the seed rules, one test-membership hash),
    `test_patient_sensitivity_config_explicit_same_test_ids`, `test_freeze_verify_byte_identical`
    (byte-identical freeze/verify), `test_extra_roundtrip_through_owner_schema`,
    `test_legacy_cvconfig_field_names_rejected` and `test_template_cv_block_equals_r41_configs` are green.
  - **XR-03 (runner base):** `test_consumer_context_subclass_runs_through_run_training` and
    `test_variant_overrides_only` are green, verifying effective model parameters, extraction pins,
    logits and lr history through the one `run_training`.
  - **XR-08 (paths):**
    - `test_paths_parity.py` is green over backend × CLI × worker (Phases 11/12 add knowledge/retrieval
      rows) × unset/absolute/relative × two CWDs;
    - `test_single_gpu_lock_per_value_kind` shows one `gpu.lock` and one accept/refuse policy, and
      `test_worker_jobs_dir_guard` is green;
    - `git log --diff-filter=A -- src/ai/wsi_ai/runtime/paths.py` shows the file created by a 05-04
      commit.
  - **XR-12 (exit codes):** `test_gpu_busy_exit_5` / `test_missing_features_exit_6` (distinct stderr
    codes, no CPU run) and `test_prepare_features_gpu_busy_exit_5` are green.
  - **R-43:** `test_gpu_lease_live_payload_closed_schema_no_internal_ids` is green, and
    `test_gpu_lease_live_json_public` is green once `wsi_ai.privacy` exists (a skip before 06-01 is the
    only allowed state).
- **Suites:** all green. The expected counts are the Phase 4 exit counts (baseline before Phase 4:
  207 / 88 / 4 / 16 / 1) plus ≥ 195 (wsi_ai), ≥ 20 (backend), ≥ 14 (experiments), 0 (vitest) and
  0 (Playwright). The exact numbers go into `AGENTS.md`. `test_api_process_does_not_import_torch` is green.
- **Docs and ADRs:** three ADRs (D-48, next free numbers, not ADR-25); ARCHITECTURE, DEV_GUIDE, TODO,
  AGENTS and `experiments/README.md` updated; `.planning/REQUIREMENTS.md` traceability at the achieved
  honesty levels.

**Consumer contract (resolved 2026-09-29, R-41..R-43; binding on Phases 6, 7, 8, 9, 11, 12, 14, 16 and 17).**
- **Held-out identity (XR-01, D-39).** The `TestLock` file is
  `<eval_locks_dir()>/<task_id>/<test_set_sha256>.json`, where `test_set_sha256` = `cv_split.json`
  `test.slide_ids_sha256` (= 16 D-06 `test_slide_ids_sha256`). Consumers obtain the lock with
  `TestLock.from_cv_split_dict(...)`. `cv_split_sha256` is provenance only and never forms a lock path.
  This applies to the 07 D-03(f) preflight, the Phase 9 preflights and the Phase 16 D-07 access records.
  Every `TestAccessGrant` and `test/test_access.json` carries `task_id` and `test_set_sha256`; they are
  owner-defined and required, so Phase 16 adds no optional arguments.
- **One CV call (XR-02, D-10..D-16).**
  - Phases 7, 9 and 16 derive the 15 outer folds, the inner splits, the refit split and the test set
    from exactly `make_cv_split(full_dataset, SITE_CV_5X3)`. The literal is
    `CVConfig(grouping="site", n_folds=5, n_repeats=3, fold_columns=("fold", None, None), inner_val_fraction=0.15, seed=1337, fold_class_balance_tolerance=2, fold_size_tolerance=0.25)`.
  - The patient-grouped sensitivity split is `make_cv_split(full_dataset, PATIENT_SENSITIVITY_CV_5X3)`
    (explicit `grouping="patient"`, `test_strategy="predefined"`, `fold_columns=None`, otherwise
    identical; same test ids).
  - Splits are read and written only through `write_cv_split` / `load_cv_split` /
    `cv_split_canonical_bytes` (D-16 bytes), and consumer fields go under `extra`. `CVConfig` has no
    `strategy`, `fold_column` or `inner_fraction`.
- **Runner base (XR-03, D-30).** `TrainingContext` is the base of consumer contexts. Phase 7
  `CVContext(TrainingContext)` adds `cfg`, `test_ids`, `test_policy` and `lease`, and its `model_config`
  is `model_overrides`. The runner, prediction logits, lr/timing history and extraction pins are
  delivered here; Phase 7 schedules no task or test for them. Phase 9 supplies only variant overrides.
- **Paths (XR-08, D-01/D-03/D-49).**
  - `paths.py` is created only by 05-04. Phase 11 extends it with `knowledge_dir()`,
    `knowledge_data_dir()` and `rag_indexes_dir()` after 05-04.
  - Every `WSI_*` dir value is absolute or refused, and `data_dir()` elsewhere means `data_root()`.
  - `splits_dir()` and `resolve_run_dir()` are provided here, so Phases 7, 9 and 16 do not edit
    `paths.py`.
- **Exit codes (XR-12, D-31).** The 07 D-05 table is the shared convention for every CLI in Phases 5–9
  and 16: 2 config, 3 integrity, 4 test access refused, 5 `gpu_busy`, 6 missing or misaligned features.
  Phase 16's `75` and `5 = missing features` are gone.
- **Committed JSON (R-43, D-47).** `experiments/benchmarks/gpu_lease_live.json` carries role labels and
  aggregates only, with no internal IDs.

</exit_checklist>

<deferred>
## Deferred Ideas

| Item | Owner |
|---|---|
| Job lanes, `priority` column, `PriorityYielder`, lease acquisition generalised via `JobKind`, torch-free error classification | Phase 14 |
| `dual_path_abmil` validation rules, multi-encoder inference, pipeline version bump, `load_attention_arrays` | Phase 9 |
| `check_amendment`, `record_pilot_g`, `cv_analysis`, `bias`, `model_card.py`, `run_cv.py`, `freeze_cv_split.py`, `refit_model.py` | Phase 7 |
| `wsi_ai.privacy.scan_public_payload` (it should reuse `paths.is_absolute_path_string` for absolute roots) | Phase 6 |
| BCa bootstrap (secondary, deployed ROC-AUC only), `evaluate_test.py`, `heldout.py` | Phase 16 |
| `rag_stats` group aggregation, `eval_protocol_rag.yaml`, RAG locks | Phase 17 |
| fp16 feature caches, an in-RAM bag cache, sorted-row HDF5 reads (only if pilot G shows I/O dominating) | Phase 7 discretion / v2 |

</deferred>

---

*Phase: 05-training-evaluation-contracts*
*Context gathered: 2026-09-29*
