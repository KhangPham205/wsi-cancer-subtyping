# Phase 16: Vision held-out evaluation - Pattern Map

**Mapped:** 2026-10-19
**Files analyzed:** 27 new or modified files (plus 6 test files)
**Analogs found:** 25 / 27 (2 files have no code analog because the Phase 10 files they extend are not in the tree yet)

All excerpts were read from the working tree (git status was clean apart from `.planning/milestone.lock` when this was mapped). Line numbers are 2026-10-19 values. Files that Phase 10 is still changing are flagged **[P10-VOLATILE]**: locate them by symbol, not by line, at execution time.

Authority order when this file disagrees with others: `16-CONTEXT.md` < `16-RESEARCH.md` (C1..C25 are verified code facts that win over CONTEXT) < the code excerpts below.

## File Classification

| New/Modified File | Role | Data Flow | Closest Analog | Match |
|---|---|---|---|---|
| `experiments/evaluate_test.py` (stages preflight/seed-refits/freeze/run/attention) | CLI orchestrator | batch + request-response, lock state machine | `experiments/run_ablation.py` (stage CLI, `_fail`, `_write_top_manifest`, `run_freeze_stage`) | exact (role + flow) |
| `experiments/heldout_report.py` | CLI renderer (torch-free) | transform (JSON in, Markdown out) | `experiments/stats_compare.py` `render_report` + `_run` | exact |
| `experiments/update_model_card.py` | CLI, atomic file update | file-I/O | `experiments/register_model.py` (`_run`, exit table, temp write then rename) | role-match |
| `experiments/configs/heldout_eval.yaml` | config (git-tracked plan) | n/a | `experiments/configs/ablation_table5.yaml` + `load_ablation_config` | role-match |
| `experiments/configs/paper_reference_values.yaml` | config (static data) | n/a | `experiments/configs/eval_protocol.yaml` (pinned, committed, safe_load) | partial |
| `experiments/refit_model.py` (add `seed` override) | CLI/lib, additive edit | batch | itself, `refit_from_cv_run` line 437 and `seed = int(inputs.split.refit.seed)` line 512 | exact |
| `experiments/run_ablation.py` (public seed-refit helper) | CLI/lib, additive edit | batch | itself, `_refit_context_hook` line 2184 and `run_refit_stage` line 2252 | exact |
| `src/ai/wsi_ai/evaluation/heldout.py` | service (torch-free aggregation) | transform | `src/ai/wsi_ai/evaluation/bias.py` `stratified_metrics` and `cv_analysis.py` summaries | role-match |
| `src/ai/wsi_ai/evaluation/wording.py` (add `held_out_label`, `descriptive_comparison_wording`, banned list) | utility | transform | itself (`comparison_wording`, `_checked`, `BANNED_PHRASES`) | exact |
| `src/ai/wsi_ai/inference/batch_predict.py` | service (torch) | request-response per bag | `src/ai/wsi_ai/inference/predictor.py` `MILPredictor` plus `training/bag_dataset.py` `resolve_bags` and `FeatureBagDataset.__getitem__` | role-match |
| `src/ai/wsi_ai/evaluation/attention_checks.py` (extensions, C8) | utility (NumPy) | transform | itself | exact |
| `src/ai/wsi_ai/inference/attention_probes.py` (extensions, C8) | utility (torch) | transform | itself | exact |
| `src/ai/wsi_ai/evaluation/test_lock.py` (optional `relpath` kwarg, C5) | service, additive edit | file-I/O | itself `write_test_access_record` line 244 | exact |
| `src/ai/wsi_ai/models/model_card.py` (1.2, `apply_held_out_results`, validator) | model/validator | CRUD on a JSON document | itself (`_held_out_block` 323, `validate_model_card` 556, `_held_out_errors` 776, `load_model_card` 811) | exact |
| `src/backend/app/schemas/analysis.py` (`ModelInfo` fields) | model (pydantic) | request-response | itself, `ModelInfo` line 70 | exact |
| `src/backend/app/services/analysis_service.py` (`_card_public_fields`) **[P10-VOLATILE]** | service | request-response | itself, `_card_public_fields` ~line 617 and `list_models` line 160 | exact |
| `src/backend/app/schemas/explainability.py` (`HeldOutTestView`) **[P10-VOLATILE]** | model (pydantic) | request-response | no `ModelCardView` yet; shape is in `10-21-PLAN.md` line 113 and frontend `HeldOutTestView` `api.ts:591` | no code analog |
| `src/frontend/src/services/api.ts` | client types | request-response | itself, `ModelInfo` line 294, `HeldOutTestView` 591, `ModelCardView` 599 | exact |
| `src/frontend/src/features/screening/heldOut.ts` (pure helpers) | utility | transform | `src/frontend/src/features/screening/screeningState.ts` (pure derivations plus `screeningState.test.ts`) | role-match |
| `src/frontend/src/features/screening/ModelCard.tsx` **[P10 not landed]** | component | request-response | none in tree; contract is `10-24-PLAN.md` lines 81-83 and 135, plus `UnverifiedMark.tsx` | no code analog |
| `src/frontend/src/features/analysis/AnalysisPanel.tsx` **[P10-VOLATILE: 10-29 migrates strings to i18n]** | component | request-response | itself, `ModelCardSummary` lines 509-558 | exact |
| `src/frontend/src/i18n/{en,vi}.ts`, `i18n.test.tsx` | config (catalogue) | n/a | `en.ts:110-133` "Model card" block and `i18n.test.tsx:152-175` | exact |
| `src/frontend/src/styles/screening.css` | style | n/a | itself (`--caution`, `--caution-bg`, 3px bar at lines 3-4, 44-45) | exact |
| `src/ai/tests/test_heldout_eval.py`, `test_heldout_attention.py` | test | n/a | `src/ai/tests/test_attention_checks.py`, `test_test_lock.py` | role-match |
| `experiments/tests/test_evaluate_test.py`, `test_heldout_report.py`, `heldout_world.py` | test | n/a | `experiments/tests/test_ablation.py` (`world` fixture, `init_repo`, `refused`) and `test_attention_checks_cli.py` (gpu_busy) | exact |
| `src/backend/tests/test_phase16_heldout_card.py`; edit `test_phase7_real_tcga.py:168` | test | n/a | `src/backend/tests/test_phase9_real_tcga.py`, `test_analysis_api.py` | role-match |

## Pattern Assignments

### `experiments/evaluate_test.py` (CLI orchestrator, lock state machine)

**Analog:** `experiments/run_ablation.py`, which is the same shape: a multi-stage CLI with `--stage`, `--resume`-style run dir, shared exit codes and a stage-ledger manifest. Do NOT copy `experiments/attention_checks.py` for the structure (its `CliError(code, error, message)` has a different constructor, RESEARCH XR-12).

**Imports pattern** (`run_ablation.py:93-178`): `import cv_common` plus `from cv_common import EXIT_CONFIG, EXIT_INTEGRITY, EXIT_TEST_REFUSED, EXIT_MISSING_FEATURES, CliError`; `from wsi_ai.evaluation.run_manifest import load_run_manifest, make_run_id, update_run_manifest, write_run_manifest`; `from wsi_ai.runtime.paths import PathConfigError, RunDirError, relative_to_repo, resolve_run_dir, resolved_paths_summary, experiments_runs_dir`; `from wsi_ai.runtime.gpu_session import GpuSession, validate_lease_mode`. Add `from wsi_ai.evaluation.test_lock import TestLock, TestAccessRefused, subject_sha256, write_test_access_record`.

**Error shape (copy verbatim, `run_ablation.py:232-236`):**
```python
def _fail(code: int, reason: str, message: str, **extra: Any) -> CliError:
    """A tabled failure with the D-45 stderr shape ``{error, reason, message}`` (plus ``exit_code`` and context)."""
    return CliError(
        code, message, {"error": reason, "reason": reason, "message": message, "exit_code": code, **extra}
    )
```

**main() / exit mapping (copy, `run_ablation.py:2849-2877`):**
```python
def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return _run(args)
    except CliError as exc:
        print(json.dumps(exc.stderr_payload()), file=sys.stderr)
        return exc.code
    except RunDirError as exc:
        payload = {"error": "run_dir_outside_runs", "reason": "run_dir_outside_runs", "message": str(exc), "exit_code": EXIT_CONFIG}
        print(json.dumps(payload), file=sys.stderr)
        return EXIT_CONFIG
    except PathConfigError as exc:
        payload = {"error": "config_invalid", "reason": "config_invalid", "message": str(exc), "exit_code": EXIT_CONFIG}
        print(json.dumps(payload), file=sys.stderr)
        return EXIT_CONFIG
```
Add `except TestAccessRefused as exc:` mapping to exit 4 with `reason = exc.reason_code`, and `except GpuBusyError` to exit 5 `gpu_busy` (pattern in `experiments/attention_checks.py:480-482`: `print(json.dumps({"error": "gpu_busy", "reason": exc.reason, "message": str(exc)}), file=sys.stderr); return EXIT_GPU_BUSY`; the `_fail` shape is preferred, RESEARCH C21).

**Exit codes** are `cv_common.py:98-105`: `EXIT_OK=0 ... EXIT_CONFIG=2, EXIT_INTEGRITY=3, EXIT_TEST_REFUSED=4, EXIT_GPU_BUSY=GPU_BUSY_EXIT_CODE (5), EXIT_MISSING_FEATURES=6`. Card exit codes 7 and 8 are in `register_model.py:92-93`.

**Run-dir argument:** `resolve_run_dir(args.resume)` (`run_ablation.py:2682`-style call; `paths.py:199-226`). A run id or a direct child of `experiments_runs_dir()`; nothing else. Relative `--config` resolves with `cv_common.resolve_arg_path` (`cv_common.py:160`: absolute as given, else `repo_root() / path`, never the CWD).

**Plan git-clean check:** `cv_common.git_tracked_and_clean(path)` (`cv_common.py:673-693`, fixed argv, `cwd=repo_root`). Tests need a tmp git repo via the `init_repo` pattern (`experiments/tests/test_ablation.py:284-291`) with `WSI_REPO_ROOT` set (`:301`).

**Lock handling (the central pattern):**
- Preflight is read-only: `TestLock.from_cv_split_dict(split_mapping)`, `.access_count()`, `.accesses()` (`test_lock.py:114-140`; `_read` never creates a file). `cv_common.read_lock`, `check_no_legacy_lock`, `lock_status` (`cv_common.py:634-669`) wrap this and raise exit 3 `legacy_lock_key` or exit 4 `test_set_already_accessed`:
```python
def lock_status(inputs: CVInputs, *, require_unaccessed: bool = True) -> dict[str, Any]:
    check_no_legacy_lock(inputs)
    status = read_lock(inputs)
    if require_unaccessed and status["access_count"] != 0:
        message = f"The held-out test set has been accessed {status['access_count']} time(s); CV runs need 0."
        raise CliError(EXIT_TEST_REFUSED, message,
            {"error": "test_access_refused", "reason_code": "test_set_already_accessed", "message": message})
    return status
```
  `cv_common.load_cv_inputs` pins only dev slides (RESEARCH C13), so `evaluate_test.py` needs its own `load_heldout_inputs(plan)` built from the same blocks (`load_task_config`, `load_labeled_dataset`, `load_cv_split`, `load_registry`).
- NEVER use `acquire` as a probe: `test_lock.py:211-220` appends a refusal record and writes the file even when it raises.
- `run` stage calls `acquire` once (`test_lock.py:164-175`): `lock.acquire(subject, subject_kind="heldout_access_set", run_id=..., honesty_level=..., protocol_sha256=..., new_access=..., reason=..., confirm_first_access=args.confirm_unlock)`. Rules in the source: same `subject_sha256` is idempotent (lines 195-199, appends an evaluation); first `TRAINED-ON-REAL` access needs `confirm_first_access` (203-206); a different subject needs `new_access` plus a reason of at least 10 non-space characters (207-210).
- The attention stage reads the subject, drops `created_at`, checks `subject_sha256(subject)` is already in `lock.accesses()` (read-only), and only then calls `acquire(..., new_access=False, confirm_first_access=False)`. Code skeleton: RESEARCH "Code Examples" lines 354-367.
- Record: `write_test_access_record(run_dir, grant)` (`test_lock.py:244-251`) writes `<run>/test/test_access.json`; `asdict(grant)` already carries `task_id` and `test_set_sha256` so no Phase 5 change is needed for those two keys (RESEARCH XR-01 row).

**Stage-ledger manifest (copy `run_ablation.py:1399-1456`, Pitfall 4):** core keys (`test_access`, `test_access_count`, `deviations`) are immutable after `write_run_manifest` (`run_manifest.py:389-405`, `_UPDATABLE_CORE_KEYS = {status, finished_at}`), so every stage ends by calling `write_run_manifest(...)` again with the prior state carried forward:
```python
write_run_manifest(
    run_dir, run_id=run_id, kind=RUN_KIND, honesty_level=inputs.honesty_level,
    config_path=cfg_path, config_sha256=cfg_sha256,
    data={"task_id": ..., "dataset_sha256": ..., "source": "cohort"},
    split={"kind": "cv", "path": relative_to_repo(inputs.split_path), "sha256": inputs.split_sha256,
           "test_set_sha256": inputs.split.test_set_sha256},
    models=[...], seeds={...}, gpu_lease=lease_blk,
    test_access={"status": "locked", "test_access_count": int(lock_blk["access_count_after"]),
                 "test_set_sha256": lock_blk["test_set_sha256"]},
    deviations=deviations, status=status,
    extra={"test_lock": dict(lock_blk), "run_started_at": started, **extra},
)
```
`RUN_KIND = "heldout"` must satisfy `^[a-z][a-z0-9_]{0,31}$` (`run_manifest.py:39`); pass the PLAN sha to `make_run_id` so the id is `YYYYMMDD-HHMM_heldout_<plan-sha8>` (D-27). Non-core extras (`reruns`, `prior_test_inferences`) go through `update_run_manifest(run_dir, **changes)`.

**Freeze stage (copy the structure of `run_freeze_stage`, `run_ablation.py:2494-2576`):** the same order is wanted: preflight, read prior manifest, lock status, build a pure document, `cv_common.final_scan`-style scan (but see Shared Patterns, scan profiles: do NOT call `final_scan` on the heldout run dir), write file once, `update_run_manifest(run_dir, freeze={...})`, print one JSON summary with `resolved_paths_summary(run_dir=run_dir, gpu_lock=gpu_lock_path())` (absolute paths on stdout only). The frozen-set document it reads has keys `{schema "refit-set/1.0", task_id, cv_split_sha256, test_set_sha256, eval_protocol_sha256, ablation_run_id, deployed_variant, deployed_model_id, variants{V0..V5:{checkpoint_ref, contract_sha256, model_id, source, temperature, weights_sha256}}}` (writer at lines 2539-2551; `FROZEN_SET_SCHEMA`/`FROZEN_SET_FILE` at 209-210).

**Seed-refits stage:** call a new public helper in `run_ablation.py` (see its entry below) that wraps `_refit_context_hook` (`run_ablation.py:2184-2195`) and `refit_model.refit_from_cv_run(...)` (`refit_model.py:437-452`; it takes `held_lease`/`session_held` so the caller owns ONE GPU session). GPU path: `cv_common.open_gpu_session(ctx, lease_cfg, holder_id=f"evaluate_test:{os.getpid()}", purpose="heldout_eval")` (`cv_common.py:1487-1504`), wrapped by `run_ablation._session_for` (`:1464-1488`) which removes an orphan run dir when the lease fails; reuse that idea for exit 5.

**Atomic jsonl and JSON writes:** `cv_common.write_jsonl_atomic(path, rows)` and `read_jsonl` (`cv_common.py:1366-1377`); `run_ablation._write_json_atomic` (`:1034`). Publish the whole `test/` output set atomically (RESEARCH Pattern 3, `.run_tmp` then `os.replace`) so a crash after the lock leaves a restartable state.

**GPU busy pattern for the lease test:** `experiments/tests/test_attention_checks_cli.py:370-385` (monkeypatch the module's `gpu_session` with a contextmanager that raises `GpuBusyError("...", reason="lease_held")`; assert code 5, `error == "gpu_busy"`, no run dir). Real lease holder variant: `test_ablation.py:1192-1265` (`hold_gpu_lease`).

---

### `experiments/heldout_report.py` (torch-free renderer)

**Analog:** `experiments/stats_compare.py` (`render_report` lines 690-865, `_run` 868-890, `main` 903-915, helpers `_num/_interval/_p/_table` 149-171).

**Rendering helpers (copy, `stats_compare.py:149-171`):**
```python
def _num(value: Any, digits: int = 3) -> str:
    number = _finite(value)
    return "undefined" if number is None else f"{number:.{digits}f}"

def _table(header: Sequence[str], rows: Sequence[Sequence[str]]) -> list[str]:
    out = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    out += ["| " + " | ".join(row) + " |" for row in rows]
    return out + [""]
```
**Banned-phrase gate at the end of `render_report` (copy, `:855-862`):** lower-case the text and raise `ValueError` on any phrase in `wording.BANNED_PHRASES`; `main` maps `ValueError` to exit 3 `report_guard` (`:913-915`). Phase 16 replaces the list with the extended one from `wording.py` (D-30), applied only to the REPORT body, the published copy and the new card/UI strings.

**Synthetic banner and label rule:** `render_report` starts with `SYNTHETIC_BANNER` when the run is not trained and never uses the model-selection wording (`:707-722`); Phase 16 uses `SYNTHETIC FIXTURE — pipeline check only, not performance` and `held_out_label(...)`. CV rows reuse `MODEL_SELECTION_LABEL` from `wsi_ai.evaluation.cv_analysis` (`cv_analysis.py:63`) verbatim.

**Write + privacy:** `analyze_cv._atomic_write_text(path, analyze_cv._checked_report(report))` (`stats_compare.py:876`) and `PrivacyLeakError` backstop exit 4 (`:879-880`). `--publish` to the fixed path `docs/vision-heldout-report.md` must pass the FULL scan (`scan_public_payload(..., forbid_internal_ids=True, url_fields=...)`, RESEARCH C7) and refuse SYNTHETIC runs (exit 2). Committed JSON/Markdown aggregates may alternatively use `wsi_ai.privacy.scan_committed_json` (`privacy.py:327`, R-43 profile that also reports `PATIENT_KEY`); pick the profile in the plan and say why.

**Run dir argument:** `cv_common.resolve_run_ref(args.run_dir)` (`stats_compare.py:869`) or `paths.resolve_run_dir`; both enforce "direct child of the runs dir".

---

### `experiments/update_model_card.py` (atomic card mutation)

**Analog:** `experiments/register_model.py` (exit table at 89-93, `RegisterError` 101-107, `_run` 520-613, `main` 642-652). Same conventions: exit 7 invalid, 8 shortcut note required, never touch `checkpoint.json`, validate on a temp copy before the rename.

**Error class and mapping (copy, `register_model.py:101-107, 642-652`):**
```python
class RegisterError(Exception):
    def __init__(self, code: int, *problems: str) -> None:
        super().__init__("; ".join(problems))
        self.code = code
        self.problems = list(problems)
...
    except RegisterError as exc:
        print("\n".join(exc.problems), file=sys.stderr)
        return exc.code
    except PathConfigError as exc:  # RunDirError is a subclass
        print(f"Refusing to register: {exc}", file=sys.stderr)
        return EXIT_SYNTHETIC
```
For Phase 16 the exit codes are: 2 (run dir outside runs, SYNTHETIC run for a trained model), 3 (weights sha not equal to a frozen member's, or card prefix mismatch), 4 (run has no recorded access), 7 (invalid card), 8 (shortcut trigger without `--shortcut-review-note`).

**Write pattern (adapt, `register_model.py:586-604`):** write into a same-directory temp, run `load_model_card(tmp_dir_copy)` to prove it still loads, then `os.replace` (not `tmp.rename`, because `model_card.json` already exists). The R-29 binding is `load_model_card` itself (`model_card.py:811-833`: returns `None` unless `checkpoint.weights_sha256 == card.model.weights_sha256` and the validator passes), so validate with it BEFORE the replace; a 1.2 dual-path card fails today (RESEARCH C2), so the validator change lands first.
```python
tmp = target_root / f".{contract.model_id}.tmp-{uuid.uuid4().hex[:8]}"
(tmp / MODEL_CARD_FILE).write_text(json.dumps(card, indent=2, allow_nan=False) + "\n", encoding="utf-8")
if load_model_card(tmp) is None:
    raise _refuse(contract, ["the written card does not load next to its checkpoint."])
```
Models dir: `wsi_ai.runtime.paths.models_dir()`; model dir: `ModelRegistry.resolve_dir` (as used at `analysis_service.py:193`). `--dry-run` prints the card and writes nothing (`register_model.py:566-581`). The shortcut check mirrors `SHORTCUT_AUC = 0.95` (`register_model.py:94`) but on the TEST ROC-AUC (D-21).

---

### `experiments/configs/heldout_eval.yaml` (plan config)

**Analog:** `experiments/configs/ablation_table5.yaml` loaded by `load_ablation_config` (`run_ablation.py:312-388`), with required-key validation `_REQUIRED_TOP_KEYS` (218) and the `_resolve(cfg_path, value)` convention (`run_ablation.py:502`, `train_mil.py:55`): file references resolve against the plan file, never the CWD. Use `yaml.safe_load` only. Preflight equality table plan to protocol (RESEARCH C10): `plan.bootstrap.ci` to `protocol.bootstrap.method`; `plan.wilson_alpha` to `protocol.alpha`; `plan.calibration.fit_on_test == (not protocol.calibration.never_fit_on_test)` (inverted polarity); descriptive pairs equal `protocol.hypotheses.descriptive`. Never compare the split's embedded protocol sha to the plan pin (C11).

### `experiments/configs/paper_reference_values.yaml`

**Analog (partial):** `experiments/configs/eval_protocol.yaml` (committed, sha-pinned, `safe_load`). Values come from `pdftotext -layout docs/s44163-026-01492-w.pdf` (RESEARCH interface catalogue, Paper values row). Every entry carries `page`, `modality`, `protocol_note`, `comparable: false` (D-31). Test: row-count (45 rows for Table 3) and best-row checks.

---

### `experiments/refit_model.py` and `experiments/run_ablation.py` (additive seed override, C9)

**Analog:** themselves. Single edit site: `refit_model.py:512`
```python
seed = int(inputs.split.refit.seed)
```
Add `seed: int | None = None` to `refit_from_cv_run` (signature at 437-452) and use `int(seed if seed is not None else inputs.split.refit.seed)`; add `--seed` to the module's CLI parser; pin test: default 1337 unchanged and `training.refit.seed` follows the argument. In `run_ablation.py` add a small public helper beside `_refit_context_hook` (`:2184-2195`) that wraps `_build_variants` (`:1160`), the hook and `variant_bytes` (`:490`) for ONE variant, so `evaluate_test.py` never imports private names. Pitfall 6: keep `aux/seed_refits/*` as the only subtree `refit_from_cv_run` writes (it scans with `check_test_ids=True`).

---

### `src/ai/wsi_ai/evaluation/heldout.py` (torch-free aggregation)

**Analog:** `src/ai/wsi_ai/evaluation/bias.py` (`stratified_metrics` 608-650) plus Phase 5 owner modules. It only wraps (R-36). Import list to copy:
```python
from wsi_ai.evaluation.metrics import (average_precision, balanced_accuracy, binary_auroc,
    brier_score, classification_metrics, nll_from_logits)        # metrics.py:30,128,144,170,236,276
from wsi_ai.evaluation.calibration import apply_temperature, calibration_summary   # :263, :173 ; NEVER fit_temperature
from wsi_ai.evaluation.uncertainty import wilson_interval        # uncertainty.py:17 -> ((lo, hi) | None, reason)
from wsi_ai.evaluation.stats import cluster_bootstrap_indices, mcnemar_exact, mcnemar_from_predictions
```
**Shared bootstrap indices (do not edit `stats.py`; C3):** `cluster_bootstrap_indices(clusters, *, strata=None, n_boot=10000, seed=1337) -> list[np.ndarray]` (`stats.py:76-130`). Call it ONCE from sorted `patient_key`s with `strata=true_index` and share the list across members; paired deltas are `metric(a, idx) - metric(b, idx)`:
```python
keys = [r["patient_key"] for r in rows_sorted_by_patient_key]
y = [r["true_index"] for r in rows_sorted_by_patient_key]
indices = cluster_bootstrap_indices(keys, strata=y, n_boot=10000, seed=1337)
```
**Undefined convention:** return `(None, reason)` and put `null` + `reason` in JSON (`binary_auroc` `metrics.py:128-141`, `average_precision` `:170-198`, `wilson_interval` returns `(None, "n = 0")`). Wilson: `ci, _ = wilson_interval(n_correct, n)` then `[float(ci[0]), float(ci[1])]` (pattern in `bias.py:628-632`).
**McNemar wrapper (C4):** `mcnemar_exact(b, c) -> McNemarResult(b, c, p_value, reason)`; rename `p_value` to `p_exact` in the output (`stats.py:612-649`).
**Calibration (D-17):** T is read from the checkpoint; `apply_temperature(logits, T)` (`calibration.py:263`) never changes argmax; `calibration_summary(y, p, equal_mass_bins=5, equal_width_bins=10)` returns `brier, nll, ece_em5, ece_ew10, reliability_em5, reliability_ew10` (`:173-206`). Test: monkeypatch `wsi_ai.evaluation.calibration.fit_temperature` to raise.
**Strata (C17):** reuse `bias.load_acquisition_metadata(dataset, qc_csv)` (`bias.py:75`) and `bias.stratified_metrics(oof_rows, metadata, strata=..., positive_index=1)` by feeding rows with constant `repeat: 0`; it groups by `rep_<r>` and returns only `n, n_correct, accuracy, accuracy_ci95, roc_auc, roc_auc_reason` per level, so add Brier and class counts on top in `heldout.py` (or extend `bias.py` additively). Single-class level: `"single class in stratum"` reason (`bias.py:635`).

---

### `src/ai/wsi_ai/evaluation/wording.py` (label + descriptive wrapper + extended banned list)

**Analog:** itself. There is NO `held_out_label` anywhere yet (grep over `src experiments` found none); `MODEL_SELECTION_LABEL` lives in `cv_analysis.py:63`, not in `wording.py`. Add the label function and constants here (D-01).

**Pattern to extend (`wording.py:35-37, 63-71, 123-136`):**
```python
BANNED_PHRASES = ("no difference", "equivalent", "outperform", "proves")
...
def _checked(text: str) -> str:
    lowered = text.lower()
    for phrase in BANNED_PHRASES:
        if phrase in lowered:
            raise ValueError(f"wording produced a banned phrase {phrase!r}: {text!r}")
    return text

def _result(code: str, text: str) -> dict[str, str]:
    return {"code": code, "text": _checked(text)}
```
`descriptive_comparison_wording(a, b, metric, delta, ci95, n)` should wrap `comparison_wording(..., family="descriptive")` (which returns code `descriptive` and text starting `Descriptive only: `, lines 123-136) and add the test-set context; it must keep `_checked`. Careful: Phase 9's `BANNED_PHRASES` is a plain tuple (case-insensitive substring); D-30's extra rules ("validated" unless preceded by "not"; "severity" except "not severity") need a regex list, so add a SECOND checker and keep the old tuple unchanged (other modules import it: `stats_compare.py:855-862`, `src/ai/tests/test_evaluation_wording.py`). Carry the V0 input-size confound sentence verbatim into every comparison involving V0 (RESEARCH Pitfall 8).
Test analog: `src/ai/tests/test_evaluation_wording.py` (`_word(**overrides)` helper, grid over codes).

---

### `src/ai/wsi_ai/inference/batch_predict.py` (torch, one implementation of the app path)

**Analog:** `src/ai/wsi_ai/inference/predictor.py` plus the bag loading of `training/bag_dataset.py`. Do not use `trainer.evaluate_bags` (D-12).

**Core path (`predictor.py:68-79, 105-139`):** `MILPredictor(contract, model, device: ResolvedDevice, instance_chunk_size=16384)` then
```python
pred = predictor.predict(embeddings, return_contributions=False, return_instance_stats=<channel attention only>)
# Prediction.probabilities, .logits, .attention [N], .instance_stats["channel_gate_mean"] [N, B], .calibrated_probabilities(T)
```
`predict` already guards empty bags (`EmptyBagError`) and embedding-dim mismatch (`IncompatibleCheckpointError`); `calibrated_probabilities(T)` (`:52-65`) is a NumPy-only temperature softmax you can cross-check against `apply_temperature`.
**Checkpoint load:** `load_checkpoint(directory, device="cpu")` returns `(contract, model)` with the SHA verified (`checkpoint.py:471-545` per RESEARCH; used at `attention_checks.py:390`). `read_contract(dir)` first.
**Bags (D-11):** `resolve_bags(processed_dir, dataset, slide_ids, selectors, *, extraction_ids=pins)` returns `(bags, missing_slide_ids, notes)` (`bag_dataset.py:146-234`); parts follow selector order; a slide with parts from different extractions is reported missing. Embeddings per bag come from the `FeatureBagDataset.__getitem__` recipe (`bag_dataset.py:262-278`): open each `BagPart` as `FeatureCacheEntry(p.feature_id, p.feature_dir, p.feature_manifest)`, `load_embeddings()`, assert `part.shape[0] == bag.patch_count`, then `np.concatenate(arrays, axis=1)`; use the full bag (the `training` flag that subsamples stays off). `check_features_compatibility(contract, [parts' manifests])` is `MILPredictor.validate_parts` (`predictor.py:93-99`). Missing or misaligned part maps to exit 6; the CLI helper `_bag_for` in `experiments/attention_checks.py:207-228` shows the exit-6 mapping (`features_missing`, `features_incompatible`, `features_misaligned`).
**Device:** default `cpu`; for cuda the R-26 order is `gpu_session(device="cuda", mode="on", holder_kind="cli", purpose="heldout_eval", ...)` (usage at `attention_checks.py:387-388`).
**Parity test:** `result.json.class_logits` is a dict by class name (RESEARCH C16): convert to a vector in `class_names` order before comparing (`max |dlogit| <= 1e-3`).

---

### `src/ai/wsi_ai/evaluation/attention_checks.py` and `inference/attention_probes.py` (C8 extensions)

**Analog:** themselves, extended additively (RESEARCH "Attention library gap list"). Constraints from the module docstrings: NumPy-only, split-agnostic, no lock import, NO parameter named `split`, `label_csv` or `slide_ids` (guard test `src/ai/tests/test_attention_checks.py:268-286`).

**Pattern to copy for new numerics:** undefined means `(None, reason)` (`spearman`, `attention_checks.py:53-70`); CIs come from `stats.cluster_bootstrap` over patient clusters, never new resampling code (`summarize_deletion`, `:184-189`):
```python
result = stats.cluster_bootstrap(
    lambda idx, diffs=diffs: float(diffs[idx].mean()) if len(idx) else None,
    clusters, n_boot=B, seed=seed,
)
...
if result.ci_low is not None and result.ci_high is not None:
    entry["ci95"] = [float(result.ci_low), float(result.ci_high)]
```
Additions: `topk_jaccard(a, b, fraction=0.10) -> (float | None, reason)` with ties by lower index (same tie rule as `deletion_probe`, `attention_probes.py:129`: `np.lexsort((np.arange(n), -attention))`); `summarize_randomization` gets a seed-averaged variant with median, mean, CI and the `median |rho| >= 0.5` flag (note the existing function indexes `r["inference_id"]`, pass `None`); `DeletionRecord` (frozen dataclass, `attention_probes.py:74-85`) gains optional flip fields defaulting to `None` so the 10-11 CLI keeps working; `summarize_stability_ci`. Decision to keep (RESEARCH A3, needs plan-review confirmation): keep the library's seeding (`torch.manual_seed(seed + index)` per stage with `fork_rng`, `attention_probes.py:60-71`) and its deletion RNG `default_rng((seed, int(q)))` (`:141`), and amend D-23/D-24 text; the 20 `rand:` recipes in the frozen subject must describe exactly this scheme. `CASCADE_STAGES = ("classifier", "attention_w", "attention_uv", "instance_encoder")` (`attention_checks.py:23`): the two pre-registered levels are `attention_uv` and `instance_encoder`.
**Orchestration loop** for `--stage attention` is re-implemented in `evaluate_test.py`, modelled on `_compute` in `experiments/attention_checks.py:231-288` (loop slides, `probes.attention_for_bag`, `probes.randomize_cascade`, `library.spearman`, `probes.deletion_probe`); never import that script.

---

### `src/ai/wsi_ai/evaluation/test_lock.py` (optional `relpath` kwarg, C5)

**Analog:** itself, `test_lock.py:244-251`:
```python
def write_test_access_record(run_dir: Path, grant: TestAccessGrant) -> Path:
    record = {"schema": TEST_ACCESS_SCHEMA, **asdict(grant)}
    assert_no_absolute_paths(record, where="test_access.json")
    out = assert_run_dir_allowed(Path(run_dir)) / "test" / "test_access.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(record, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    return out
```
Add `relpath: str = "test/test_access.json"` (reject `..` and absolute values; keep under `<run>/test/`), default unchanged and pinned in `src/ai/tests/test_test_lock.py` (helpers `make_cv_split_dict`, `locks_root`, `acquire` at lines 24-60). Zero-change alternative: pass `run_dir / "test" / "rerun_1"` (output nests at `.../rerun_1/test/test_access.json`).

---

### `src/ai/wsi_ai/models/model_card.py` (schema 1.2, `apply_held_out_results`, validator)

**Analog:** itself. Critical divergences (RESEARCH C1, C2):
- The block key is TOP-LEVEL `card["held_out_test"]`, not `metrics.held_out_test`. Current shape (`model_card.py:323-329`): `{"status": "not_yet_evaluated", "text": "Held-out test: not yet evaluated", "test_access_count": 0}`. Keep those three keys valid for existing consumers and put the D-33 `metrics{...}` dict INSIDE `held_out_test`.
- Constants at `:44-49` (`MODEL_CARD_SCHEMA_1_1 = "model-card/1.1"`, `HELD_OUT_EVALUATED_STATUS = "evaluated"`): add `MODEL_CARD_SCHEMA_1_2 = "model-card/1.2"`.
- Replace both `== MODEL_CARD_SCHEMA_1_1` gates by "1.1 or 1.2": `:587` (`run_honesty_levels` rule) and `:619-622`:
```python
if schema == MODEL_CARD_SCHEMA_1_1:
    errors.extend(_v11_errors(card, contract, deployed_variant))
elif _is_dual_path(contract):
    errors.append(f"a dual-path checkpoint requires a {MODEL_CARD_SCHEMA_1_1} card (licences and encoder count).")
```
  Otherwise a 1.2 V1..V5 card fails validation, `load_model_card` returns `None` and the card vanishes from `GET /api/models`.
- Extend `_held_out_errors` (`:776-792`) with the D-33 rules for `status == "evaluated"` (label starts "held-out estimate", `n_patients >= 1`, `ci95` length 2, run-id regex `^\d{8}-\d{4}_heldout_[0-9a-f]{8}$`, `member_weights_sha256_prefix == model.weights_sha256_prefix`, no "evaluated once" text when `test_access_count > 1`). Existing style: append strings to `errors`, never raise. Privacy is already enforced for the whole card at `:567-570` via `scan_public_payload(card, url_fields=URL_FIELDS, forbid_internal_ids=True)`, so the block must not contain `data/...` paths or `attention.h5`.
- `apply_held_out_results(card, block) -> dict` mutates a copy and updates `honesty_note` plus `limitations`; never call `build_model_card` after the unlock (`_test_access_problems`, `:305-320`, refuses manifests with access).
Test analog: `src/ai/tests/test_model_card.py` (`build_trained`, `write_model_dir`, `dual_trained_contract` / `build_dual` at 545-588, `test_evaluated_status_requires_access` at 271).

---

### Backend: `schemas/analysis.py`, `services/analysis_service.py`, `schemas/explainability.py`

**`ModelInfo` (`schemas/analysis.py:70-102`)** is the pattern: optional additive fields with defaults, comment citing the decision, e.g.
```python
held_out_test_status: Literal["not_yet_evaluated", "evaluated"] | None = None
cv_estimate: dict[str, Any] | None = None  # {metric, mean, ci95, label}
```
Add `held_out_roc_auc: dict[str, Any] | None = None` (`{value, ci95, n_patients, n_institutions, label}`), `held_out_test_access_count: int | None = None` and (UI-SPEC O1) `held_out_rerun_count: int | None = None`.

**`_card_public_fields` [P10-VOLATILE] (`analysis_service.py` ~617-640):** named-field copy from the validated card, never the raw card:
```python
def section(name: str) -> dict[str, Any]:
    value = card.get(name)
    return value if isinstance(value, dict) else {}
...
cv = section("cv_estimate")
return {
    "honesty_level": card.get("honesty_level"),
    "held_out_test_status": section("held_out_test").get("status"),
    "cv_estimate": {k: cv.get(k) for k in ("metric", "mean", "ci95", "label")} if cv else None,
```
Add the held-out fields the same way from `section("held_out_test")`, with the same `{k: block.get(k) ...}` projection. `list_models` (`:160-185`) spreads `**card`, so no change there. `_card_summary` caches by `(mtime_ns(model_card.json), mtime_ns(checkpoint.json))` (`:196-201`), which is why an in-place card rewrite shows without a reset.
**Import guard:** `test_analysis_api.py:178-196` must stay green (backend never imports torch). Test pattern: `scan_public_payload` over API bodies.

**`HeldOutTestView` (Phase 10 `app/schemas/explainability.py`): no analog in the tree.** `10-21-PLAN.md:113` states the projection rule (`metrics {cv, held_out_test: {status, text, test_access_count}}` read by explicit `.get()` from the top-level `held_out_test`) and `:137` the test `test_card_projection_evaluated_generic` (an unknown key is dropped). Phase 16 extends it with typed optional fields and FLATTENS `held_out_test.metrics` into the entry keys listed in `16-UI-SPEC.md` "Typed data contract" (option (a), RESEARCH C1/A4). Re-read the 10-21 SUMMARY first.

**Real-test edit (C15):** `src/backend/tests/test_phase7_real_tcga.py:168` asserts `entry["held_out_test_status"] == "not_yet_evaluated"` against the real registered V0 card; make it accept `evaluated` (read the real lock count read-only).

---

### Frontend: `services/api.ts`

**Analog:** itself. Additive optional fields with the Phase comment style (`api.ts:312-321`):
```ts
held_out_test_status?: "not_yet_evaluated" | "evaluated" | null;
cv_estimate?: { metric: string; mean: number | null; ci95: [number | null, number | null] | null; label: string } | null;
```
and the generic view with an index signature that Phase 16 types further (`api.ts:591-596`):
```ts
export interface HeldOutTestView {
  status: string;
  text: string;
  test_access_count: number;
  [extra: string]: unknown;
}
```
Add the named optional fields from `16-UI-SPEC.md` ("Typed data contract") and `held_out_roc_auc?`, `held_out_test_access_count?`, `held_out_rerun_count?` on `ModelInfo`. Test: `services/api.test.ts` lines ~300-320 hold the existing `held_out_test` fixture; add one evaluated fixture proving the types compile.

### Frontend: `features/screening/heldOut.ts` (pure helpers)

**Analog:** `features/screening/screeningState.ts` with `screeningState.test.ts` (pure derivation from a `ModelCardView`, test lines 364-372 build `metrics.held_out_test` fixtures). Contents per UI-SPEC: `heldOutGuard`, row builder, `formatCi`, `isHeldOutMetricEntry`. Numbers via `formatNumber(v, lang, { fractionDigits: 3 })` and `formatInteger` from `i18n/format.ts:49-70`; these throw `RangeError` on non-finite input, so wrap and render `modelcard.na`. No `toFixed`, no `formatPercent` in new code.

### Frontend: `features/analysis/AnalysisPanel.tsx` [P10-VOLATILE: 10-29 migrates literals to `t()`]

**Analog:** itself, `ModelCardSummary` (`AnalysisPanel.tsx:509-558`). The held-out span to change:
```tsx
const heldOut =
  model.held_out_test_status === "evaluated"
    ? PHASE7_UI_STRINGS.heldOutEvaluated
    : PHASE7_UI_STRINGS.heldOutNotEvaluated;
...
<span data-testid="analysis-held-out-status">{heldOut}</span>
```
Keep `PHASE7_UI_STRINGS` (`:30-43`, exported, read by the wording test) and its two held-out strings byte-identical; the existing test `states CI n/a and an evaluated held-out status without inventing numbers` (`AnalysisPanel.test.tsx:386-398`) must pass unmodified, so the numeric line renders only when `held_out_roc_auc` passes the guard (UI-SPEC E16-4). Today the panel uses English literals and `.toFixed(3)` for the CV number (`:524, 530`); after 10-29 it uses `useT`. Bind to test ids, not lines. Test fixture helpers: `status(...)`, `predictionStatus(...)`, `mockFetch` in `AnalysisPanel.test.tsx`.

### Frontend: `features/screening/ModelCard.tsx` (NOT IN TREE)

No component to copy: `features/screening/` currently holds only `UnverifiedMark.tsx`, hooks and `screeningState`. The contract it must meet comes from `10-24-PLAN.md` (test ids `modelcard`, `modelcard-held-out`, `modelcard-metrics-table`, props `ModelCard({card, status, errorDetail, texts})`, lines 81-83, 135). Phase 16 amends 10-24's output; the executor must read the 10-24 SUMMARY first. Reusable pieces already present: `UnverifiedMark` (`UnverifiedMark.tsx`, shown for VI), `useModelCard` (`useModelCard.ts`), `useT`/`useLang` from `../../i18n`.

### Frontend: `i18n/{en,vi}.ts`, `i18n.test.tsx`

**Analog:** `en.ts:110-133` (flat lowercase dotted snake_case; E16-1/C14, NOT camelCase):
```ts
"modelcard.na": "n/a",
"modelcard.row.held_out_test": "Held-out test",
"modelcard.row.weights_sha": "Weights SHA-256 (first 12)",
```
VI sibling `vi.ts:127`: `"modelcard.row.held_out_test": "Kiểm thử giữ lại"`. New keys are `modelcard.held_out.*` and `analysis.held_out.*` (list in `16-UI-SPEC.md`). `i18n.test.tsx` enforces en/vi key parity, NFC, forbidden terms, interpolation-variable names and a `REQUIRED_KEYS` list (`:168`); values that read the same in both languages go in `SAME_IN_BOTH_LANGUAGES` (`:152-162`; add `ROC-AUC`, `Macro-F1`, `PR-AUC ({class})`, `Bootstrap`, `Wilson`). Interpolation uses `{name}` tokens through `t`.

### `src/frontend/src/styles/screening.css`

**Analog:** itself. Caution-note pattern (`screening.css:3-4, 44-45`): `--caution: #e3b341; --caution-bg: rgba(227,179,65,0.12);` and `background: linear-gradient(var(--caution-bg), var(--caution-bg)), var(--bg-elev); border-left: 3px solid var(--caution);`. `.analysis-details` styles are in `global.css:314-315`. New rules `.heldout-*` only; no new token; never `--ok`.

---

### Tests

- **`experiments/tests/heldout_world.py` + `test_evaluate_test.py`:** analog `test_ablation.py`. The fixture is `world = run_ablation_world(tmp_path)` from `site_cohort_fixtures` (`test_ablation.py:51-53`); helpers `run_main(args, capsys)` (`:56-60`), `stderr_json` (`:63-64`), `refused(world, capsys, ...)` (`:67-71`), `edit_config` (`:74-80`), `init_repo` (`:284-291`), `planted_lock`/lock tests (`:213-283`, including `test_lock_key_invariant_to_dev_folds_and_serialisation` at 253, the XR-01 acceptance analog), `test_ablation_gpu_busy_exit_5_no_cpu_fallback` (`:1218`), `test_ablation_never_touches_test_slides` (`:1072`). `experiments/conftest.py` isolates `WSI_EVAL_LOCKS_DIR`, `WSI_EXPERIMENTS_RUNS_DIR`, `WSI_PROCESSED_DIR`, `WSI_MODELS_DIR`, `WSI_SPLITS_DIR`, `WSI_JOBS_DIR` to `tmp_path` (autouse); `--allow-synthetic-fixture` must additionally refuse real `data/`/`experiments/runs/` dirs. Pitfall 10: a first `SYNTHETIC-TESTED` access is granted without confirmation (`test_lock.py:203-206`), so the `--confirm-unlock` refusal needs a tiny trained-provenance fixture world in tmp.
- **`src/ai/tests/test_heldout_eval.py`:** analog `test_test_lock.py` (parametrised helpers, `tmp_path` locks) and `test_stats.py`/`test_uncertainty.py` for hand-computed values (Wilson 27/30 = [0.7438, 0.9654]; McNemar b=6,c=0 gives p=0.03125).
- **`test_heldout_attention.py`:** analog `src/ai/tests/test_attention_checks.py` (and keep its split-agnostic guard green).
- **`test_phase16_heldout_card.py`:** analog `src/backend/tests/test_phase9_real_tcga.py` (skip-guarded real-state checks) and `test_analysis_api.py`.

## Shared Patterns

### One error shape and one exit table
**Source:** `experiments/run_ablation.py:232-236` (`_fail`) and `experiments/cv_common.py:98-105, 134-156` (`CliError`, `reasoned_error`).
**Apply to:** `evaluate_test.py`, `heldout_report.py`, `update_model_card.py` (the card CLI may keep `register_model.py`'s `RegisterError` style with codes 2/3/4/7/8).
stderr is one JSON line `{error, reason, message, exit_code}`; stdout is one JSON summary with absolute resolved paths, and files on disk hold repo-relative paths only (`relative_to_repo`, `assert_no_absolute_paths`).

### Path and run-dir resolution (R-25)
**Source:** `wsi_ai/runtime/paths.py:199-226` (`resolve_run_dir`), `cv_common.resolve_arg_path` (`cv_common.py:160`), `paths.eval_locks_dir()`, `models_dir()`, `processed_dir()`, `experiments_runs_dir()`.
**Apply to:** every new CLI; nothing depends on the CWD; no new `WSI_*` settings.

### Two privacy scan profiles (RESEARCH C7, Pitfall 3)
**Source:** `wsi_ai/privacy.py:240-280` (`scan_public_payload(obj, url_fields=(), forbid_internal_ids=False)`, `assert_public_payload_clean`) and `wsi_ai/evaluation/cv_analysis.py:584-609` (`scan_run_dir`, "PATH_LIKE is deliberately not part of this scan").
**Apply to:** (1) run-dir files (`predictions.jsonl`, `metrics.json`, manifests): `scan_run_dir(run_dir, check_test_ids=False)` plus `assert_no_absolute_paths`; never `cv_common.final_scan` on the heldout run dir (it flags every test id and sets `refused_test_ids`). (2) the model card, API bodies and `docs/vision-heldout-report.md`: the FULL `scan_public_payload(..., forbid_internal_ids=True)`; these must not mention `attention.h5`, `model_weights.pt`, `data/...`, `experiments/runs/` or URLs outside `url_fields`. Probe strings that FAIL the full scan: `{"lock_file_rel": "data/eval_locks/.../<12hex>.json"}` and `"see attention.h5 for details"` (PATH_LIKE). `{"patient_key": "pat_0123456789abcdef"}` is clean.
`patient_key` comes from `wsi_ai.tasks.labels.patient_key(task_id, patient_id)` (used at `experiments/attention_checks.py:193-203`); the barcode never leaves memory.

### Stage-ledger manifest
**Source:** `run_ablation._write_top_manifest` (`run_ablation.py:1399-1456`) over `run_manifest.write_run_manifest` (`run_manifest.py:306-376`).
**Apply to:** every `evaluate_test.py` stage (preflight, seed-refits, freeze, run, attention): rewrite with carried-forward `deviations`, `test_access`, `test_access_count`; `update_run_manifest` only for non-core extras.

### Torch-free modules and one implementation
**Apply to:** `heldout.py`, `wording.py`, `heldout_report.py`, backend code import no torch. Statistics delegate to Phase 5 modules (R-36); attention numerics live only in `wsi_ai.evaluation.attention_checks`. A divergence is fixed in the owner module, never duplicated.

### Undefined-value convention
**Source:** `metrics.py:128-141`, `uncertainty.py:17-48`, `attention_checks.py:53-70`: `(None, reason)` in Python; `null` + `reason` in JSON; never 0. Strict JSON output: non-finite floats become `None` (`_json_safe`, `experiments/attention_checks.py:116-124`; `json.dumps(..., allow_nan=False)` as in `register_model.py:567`).

### Honesty and label rendering
**Apply to:** report, card, API, UI: the access count is always rendered from `test_access_count`; the phrase "evaluated once" is never generated; held-out values never appear without their CI; CV numbers keep `MODEL_SELECTION_LABEL` (`cv_analysis.py:63`).

## No Analog Found

| File | Role | Data Flow | Reason |
|---|---|---|---|
| `src/frontend/src/features/screening/ModelCard.tsx` | component | request-response | Phase 10 plan 10-24 has not landed; only `UnverifiedMark.tsx`, hooks and `screeningState.ts` exist. Build on the 10-24 output and its SUMMARY. |
| `src/backend/app/schemas/explainability.py` `ModelCardView` / `HeldOutTestView` | model | request-response | Phase 10 plan 10-21 has not landed (file has only grid/legend views). Use `10-21-PLAN.md:113,137` and the frontend `HeldOutTestView` at `api.ts:591` as the shape. |
| `experiments/configs/paper_reference_values.yaml` | config | static data | No existing transcribed-paper-values file; use `eval_protocol.yaml` only for the committed-and-pinned convention. Values come from `pdftotext` of `docs/s44163-026-01492-w.pdf`. |

## Concurrency notes (Phase 10 is executing in this checkout)

Cited analogs that Phase 10 is still changing, to re-read at execution time: `src/backend/app/services/analysis_service.py` (10-14/10-21/10-29 edit it; `_card_public_fields` ~617 and `list_models` 160 move), `src/backend/app/schemas/explainability.py`, `src/frontend/src/features/analysis/AnalysisPanel.tsx` (10-29 string migration), `src/frontend/src/i18n/{en,vi}.ts` and `i18n.test.tsx` (10 key sets), `src/frontend/src/services/api.ts` (10-15 complete, more types may land). Stable analogs (Phase 5/7/9 owners, committed): `run_ablation.py`, `cv_common.py`, `register_model.py`, `refit_model.py`, `stats_compare.py`, `test_lock.py`, `model_card.py`, `wording.py`, `attention_checks.py` (10-06/10-11 complete).

## Metadata

**Analog search scope:** `experiments/` (CLIs, configs, tests), `src/ai/wsi_ai/{evaluation,inference,models,training,runtime}`, `src/ai/tests`, `src/backend/app/{schemas,services}` and `src/backend/tests`, `src/frontend/src/{services,features,i18n,styles}`.
**Files scanned:** about 45 read (full or ranged), about 120 listed or grepped.
**Pattern extraction date:** 2026-10-19
