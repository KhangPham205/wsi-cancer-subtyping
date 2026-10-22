"""Train and evaluate a MIL slide classifier on cached patch embeddings.

Thin CLI over :func:`wsi_ai.training.runner.run_training` (TRN-01).

Protocol
--------
0. Held-out access is denied by default (D-03(d)): a dataset with any ``split == test`` row, or a task
   YAML that declares ``dataset.cohort_id`` / ``dataset.test_split``, exits 4 and points to
   ``experiments/run_cv.py`` before any run directory is created, unless the config says
   ``test_policy: evaluate`` AND ``--new-test-access --reason TEXT`` are given (``test_policy: locked``
   always refuses; the key defaults to locked behaviour for such datasets).
1. Load and validate the task config and labeled dataset manifest.
2. Patient-grouped (leakage-free) train/val/test split — or the dataset's
   predefined split — persisted as ``split.json``.
3. Select compatible feature caches (encoder + preprocessing + patch
   definition must match; see ``features`` in the config).
4. Train on ``train``; select the checkpoint and early-stop on ``val`` only.
5. Held-out test gate (D-43): the content-keyed ``TestLock`` decides whether
   the test set may be evaluated; it is evaluated at most once per checkpoint. A failure after a
   granted access still writes ``report.json`` and ``run_manifest.json`` (status
   ``granted_evaluation_failed``) and exits 3 (6 for missing test features); a busy or unreadable
   lock file exits 3.
6. Write ``report.json`` (``train-report/1.1``), ``run_manifest.json`` and the
   checkpoint contract.

The checkpoint is written into the run directory. Promote it to the trusted
model registry explicitly with ``experiments/register_model.py``.

Example::

    python experiments/train_mil.py --config experiments/configs/train_abmil.yaml
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

import yaml
from wsi_ai.evaluation.protocol import protocol_file_sha256
from wsi_ai.evaluation.run_manifest import (
    honesty_level_for,
    make_run_id,
    write_run_manifest,
)
from wsi_ai.evaluation.test_lock import (
    TestAccessGrant,
    TestAccessRefused,
    TestLock,
    access_count_line,
    write_test_access_record,
)
from wsi_ai.features.encoder_specs import (
    UnknownEncoderError,
    encoder_availability,
    get_encoder_spec,
)
from wsi_ai.models.checkpoint import (
    PROVENANCE_SYNTHETIC,
    PROVENANCE_TRAINED,
    software_versions,
)
from wsi_ai.models.factory import supported_architectures
from wsi_ai.runtime.filelock import LockBusyError
from wsi_ai.runtime.gpu_session import (
    GPU_BUSY_EXIT_CODE,
    GpuBusyError,
    GpuLeaseConfigError,
    add_gpu_lease_arguments,
    gpu_session,
    validate_lease_mode,
)
from wsi_ai.runtime.paths import (
    PathConfigError,
    assert_run_dir_allowed,
    gpu_lock_path,
    resolved_paths_summary,
)
from wsi_ai.tasks.labels import load_labeled_dataset
from wsi_ai.tasks.splits import SplitConfig, make_split, test_set_sha256
from wsi_ai.tasks.task_config import PredictionUnit, load_task_config, public_task_dict
from wsi_ai.training.bag_dataset import FeatureSelector, resolve_bags
from wsi_ai.training.runner import (
    FeatureIdentityError,
    MissingFeaturesError,
    TrainingContext,
    TrainingDivergedError,
    evaluate_ids,
    load_training_defaults,
    merge_training_config,
    run_training,
)
from wsi_ai.training.trainer import TrainingConfig, TrainingConfigError

REPORT_SCHEMA = "train-report/1.1"
# Shared exit-code table (07 D-05): 0 ok, 1 training diverged, 2 config, 3 integrity, 4 test access
# refused, 5 gpu_busy, 6 missing features. Neither 5 nor 6 ever falls back to training on the CPU.
EXIT_OK = 0
# >= 1 batch item failed (prepare: slide; training CLIs: diverged run); stderr carries the reason
# (07-16 decision on 05-REVIEW WR-02).
EXIT_ITEMS_FAILED = 1
EXIT_CONFIG = 2
EXIT_INTEGRITY = 3
EXIT_TEST_REFUSED = 4
EXIT_MISSING_FEATURES = 6
TEST_POLICIES = ("locked", "evaluate")
DEFAULT_LEASE_WAIT_S = 1800.0
DEFAULT_MIN_FREE_VRAM_GIB = 1.0
_LEASE_MODES = {"auto": "auto", "true": "on", "on": "on", "false": "off", "off": "off"}


class CliError(Exception):
    """A tabled failure: print ``message`` (or the JSON ``payload``) to stderr and return ``code``."""

    def __init__(self, code: int, message: str, payload: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.payload = payload


def _resolve(base: Path, value: str | None) -> Path | None:
    if value is None:
        return None
    p = Path(value)
    return p if p.is_absolute() else (base / p).resolve()


def load_config(path: Path) -> dict[str, Any]:
    cfg = yaml.safe_load(path.read_text())
    if not isinstance(cfg, dict):
        raise CliError(EXIT_CONFIG, "Training config must be a mapping.")
    for key in ("run_name", "task_config", "processed_dir", "output_dir", "features", "model_id"):
        if key not in cfg:
            raise CliError(EXIT_CONFIG, f"Training config is missing '{key}'.")
    return cfg


def _headline(m: dict[str, Any] | None) -> dict[str, Any] | None:
    if m is None:
        return None
    return {k: m.get(k) for k in ("n_samples", "accuracy", "macro_f1", "macro_auroc")}


def _lease_settings(args: argparse.Namespace, cfg: dict[str, Any]) -> tuple[str, float, str | None, float]:
    """Effective ``(mode, wait_s, ollama_host, min_free_vram_gib)``: explicit flag, else ``lease:`` block, else default."""
    block = cfg.get("lease") or {}
    if not isinstance(block, dict):
        raise CliError(EXIT_CONFIG, "The 'lease' config block must be a mapping.")
    unknown = sorted(set(block) - {"enabled", "wait_s", "ollama_host", "min_free_vram_gib"})
    if unknown:
        raise CliError(EXIT_CONFIG, f"Unknown lease keys {unknown}.")
    if args.gpu_lease is not None:
        mode = args.gpu_lease
    else:
        raw = block.get("enabled", "auto")
        mode = _LEASE_MODES.get(str(raw).lower())
        if mode is None:
            raise CliError(EXIT_CONFIG, "lease.enabled must be auto, true or false.")
    try:
        wait_s = float(args.lease_wait_s if args.lease_wait_s is not None else block.get("wait_s", DEFAULT_LEASE_WAIT_S))
        min_free = float(
            args.min_free_vram_gib if args.min_free_vram_gib is not None
            else block.get("min_free_vram_gib", DEFAULT_MIN_FREE_VRAM_GIB)
        )
    except (TypeError, ValueError):
        raise CliError(EXIT_CONFIG, "lease.wait_s and lease.min_free_vram_gib must be numbers.") from None
    host = args.ollama_host if args.ollama_host is not None else block.get("ollama_host")
    return mode, wait_s, host, min_free


def _preflight_features(
    ctx: TrainingContext, id_sets: dict[str, list[str]]
) -> None:
    """Fail on missing caches BEFORE taking the GPU lease or training (exit 6, counts only)."""
    if ctx.missing_features != "error":
        return
    missing: dict[str, list[str]] = {}
    for name, ids in id_sets.items():
        _, gone, _ = resolve_bags(ctx.processed_dir, ctx.dataset, list(ids), list(ctx.selectors))
        missing[name] = gone
    n_missing = sum(len(v) for v in missing.values())
    if n_missing:
        raise MissingFeaturesError(n_missing, missing)


def _encoder_entries(feat_cfg: Any) -> tuple[list[dict[str, Any]], tuple[str, ...]]:
    """``features.encoders`` (D-31) or the legacy single ``encoder_id`` -> ``(entries, roles)``; both styles -> exit 2."""
    if not isinstance(feat_cfg, dict):
        raise CliError(EXIT_CONFIG, "The 'features' config block must be a mapping.")
    has_list = "encoders" in feat_cfg
    has_legacy = "encoder_id" in feat_cfg or "encoder_weights_dir" in feat_cfg
    if has_list and has_legacy:
        raise CliError(
            EXIT_CONFIG,
            "Use either features.encoders or features.encoder_id/encoder_weights_dir, not both.",
        )
    if not has_list:
        if "encoder_id" not in feat_cfg:
            raise CliError(EXIT_CONFIG, "features must set encoder_id or encoders.")
        entry = {"role": "primary", "encoder_id": feat_cfg["encoder_id"],
                 "encoder_weights_dir": feat_cfg.get("encoder_weights_dir")}
        return [entry], ("primary",)
    raw = feat_cfg["encoders"]
    if not isinstance(raw, list) or not raw:
        raise CliError(EXIT_CONFIG, "features.encoders must be a non-empty list.")
    entries: list[dict[str, Any]] = []
    for item in raw:
        if not isinstance(item, dict) or not item.get("role") or not item.get("encoder_id"):
            raise CliError(EXIT_CONFIG, "Every features.encoders entry needs 'role' and 'encoder_id'.")
        unknown = sorted(set(item) - {"role", "encoder_id", "encoder_weights_dir"})
        if unknown:
            raise CliError(EXIT_CONFIG, f"Unknown features.encoders keys {unknown}.")
        entries.append({"role": str(item["role"]), "encoder_id": str(item["encoder_id"]),
                        "encoder_weights_dir": item.get("encoder_weights_dir")})
    roles = tuple(e["role"] for e in entries)
    if len(set(roles)) != len(roles):
        raise CliError(EXIT_CONFIG, "features.encoders roles must be unique.")
    return entries, roles


def _training_settings(cfg: dict[str, Any], base: Path) -> tuple[TrainingConfig, dict[str, Any]]:
    """``(TrainingConfig, model overrides)``; ``training_defaults`` is merged first when set (D-31)."""
    training = cfg.get("training", {}) or {}
    model = cfg.get("model", {}) or {}
    try:
        if cfg.get("training_defaults"):
            defaults = load_training_defaults(_resolve(base, str(cfg["training_defaults"])))
            training, model = merge_training_config(defaults, {"training": training, "model": model})
        return TrainingConfig(**training), dict(model)
    except OSError as exc:
        raise CliError(EXIT_CONFIG, f"Cannot read training_defaults: {exc.strerror}") from None
    except (TrainingConfigError, TypeError, ValueError) as exc:
        raise CliError(EXIT_CONFIG, f"Invalid training config: {exc}") from None


def _build_selector(feat_cfg: dict[str, Any], base: Path, provenance: str) -> FeatureSelector:
    weights_sha = preprocessing_fp = None
    try:
        spec = get_encoder_spec(feat_cfg["encoder_id"])
        preprocessing_fp = spec.preprocessing.fingerprint()
        weights_dir = _resolve(base, feat_cfg.get("encoder_weights_dir"))
        if weights_dir is not None:
            avail = encoder_availability(spec, weights_dir)
            if not avail["available"]:
                raise CliError(EXIT_CONFIG, f"Encoder weights unavailable: {avail['reason']}")
            weights_sha = avail["weights_sha256"]
    except UnknownEncoderError:
        if provenance == PROVENANCE_TRAINED:
            raise CliError(EXIT_CONFIG, f"Unknown encoder '{feat_cfg['encoder_id']}'.") from None
    return FeatureSelector(
        encoder_id=feat_cfg["encoder_id"],
        encoder_weights_sha256=weights_sha,
        preprocessing_fingerprint=preprocessing_fp,
        patch_signature=feat_cfg.get("patch_extraction"),
    )


def _test_gate(
    task_id: str,
    test_ids: list[str],
    *,
    weights_sha256: str,
    run_id: str,
    provenance: str,
    new_access: bool = False,
    reason: str | None = None,
    confirm_first_access: bool = False,
) -> tuple[str, dict[str, Any], TestAccessGrant | None, TestAccessRefused | None]:
    """D-43: ``(status, access dict, grant, refusal)``; status is granted | refused | locked_not_evaluated."""
    lock = TestLock(task_id, test_set_sha256(test_ids))
    try:
        grant = lock.acquire(
            subject={"checkpoint_sha256s": [weights_sha256]},
            subject_kind="checkpoint_set",
            run_id=run_id,
            honesty_level=honesty_level_for(provenance),
            protocol_sha256=protocol_file_sha256(),
            new_access=new_access,
            reason=reason,
            confirm_first_access=confirm_first_access,
        )
    except (LockBusyError, json.JSONDecodeError):
        raise CliError(
            EXIT_INTEGRITY, "the held-out test lock is busy or unreadable",
            {"error": "test_lock_unavailable", "message": "the held-out test lock is busy or unreadable"},
        ) from None
    except TestAccessRefused as exc:
        status = "locked_not_evaluated" if exc.reason_code == "first_access_requires_confirmation" else "refused"
        access = {
            "status": status,
            "count": exc.access_count,
            "access_index": None,
            "is_new": False,
            "test_set_sha256": lock.test_set_sha256,
            "lock_file_rel": None,
            "reason_code": exc.reason_code,
        }
        return status, access, None, exc
    access = {
        "status": "granted",
        "count": grant.test_access_count,
        "access_index": grant.access_index,
        "is_new": grant.is_new,
        "test_set_sha256": grant.test_set_sha256,
        "lock_file_rel": grant.lock_file_rel,
        "reason_code": None,
    }
    return "granted", access, grant, None


def _check_held_out_denied(
    test_policy: str | None, task: Any, dataset: Any, args: argparse.Namespace
) -> None:
    """D-03(d): deny held-out access for cohort-style datasets unless explicitly released.

    Triggers on any ``split == test`` row or a task YAML declaring ``dataset.cohort_id`` /
    ``dataset.test_split``. Passes only with ``test_policy: evaluate`` AND ``--new-test-access`` AND a
    non-empty ``--reason`` (the Phase 5 lock still decides afterwards). Runs before any run directory
    exists and before any bag is resolved.
    """
    block = task.extra.get("dataset")
    declared = isinstance(block, dict) and ("cohort_id" in block or "test_split" in block)
    if not declared and not any(sample.split == "test" for sample in dataset.samples):
        return
    if test_policy == "evaluate" and args.new_test_access and (args.reason or "").strip():
        return
    message = (
        "This dataset has a locked held-out test set; train cohort models with experiments/run_cv.py (D-03)."
    )
    raise CliError(
        EXIT_TEST_REFUSED, message,
        {"error": "test_access_refused", "reason": "cohort_test_locked", "message": message},
    )


def _run(args: argparse.Namespace) -> int:
    cfg_path = args.config.resolve()
    base = cfg_path.parent
    cfg = load_config(cfg_path)
    cfg_bytes = cfg_path.read_bytes()

    provenance = cfg.get("provenance", PROVENANCE_TRAINED)
    if provenance not in (PROVENANCE_TRAINED, PROVENANCE_SYNTHETIC):
        raise CliError(EXIT_CONFIG, f"provenance must be '{PROVENANCE_TRAINED}' or '{PROVENANCE_SYNTHETIC}'.")
    if args.new_test_access and not (args.reason or "").strip():
        raise CliError(EXIT_CONFIG, "--new-test-access requires --reason TEXT.")
    test_policy = cfg.get("test_policy")
    if test_policy is not None and test_policy not in TEST_POLICIES:
        raise CliError(EXIT_CONFIG, f"test_policy must be one of {list(TEST_POLICIES)}.")

    # ---- validate training, architecture, features + lease before any CUDA call (R-26) ---
    training_config, model_overrides = _training_settings(cfg, base)
    architecture = str(cfg.get("architecture", "abmil"))
    if architecture not in supported_architectures():
        raise CliError(
            EXIT_CONFIG,
            f"Unknown architecture '{architecture}'; supported: {list(supported_architectures())}.",
        )
    encoder_entries, encoder_roles = _encoder_entries(cfg["features"])
    lease_mode, lease_wait_s, ollama_host, min_free_gib = _lease_settings(args, cfg)
    try:
        validate_lease_mode(lease_mode, training_config.device)
    except GpuLeaseConfigError as exc:
        raise CliError(EXIT_CONFIG, str(exc)) from None

    # ---- task + labels ---------------------------------------------------------
    task = load_task_config(_resolve(base, cfg["task_config"]))
    if task.prediction_unit != PredictionUnit.SLIDE:
        raise CliError(EXIT_CONFIG, "Phase 3 trains slide-level classifiers only (prediction_unit: slide).")
    if provenance == PROVENANCE_TRAINED and not (task.label_source or "").strip():
        raise CliError(EXIT_CONFIG, "Document where the labels come from (task.label_source) before training.")
    if task.dataset_manifest is None:
        raise CliError(EXIT_CONFIG, "The task config must set dataset_manifest.")
    data_dir = _resolve(base, cfg.get("data_dir"))
    dataset = load_labeled_dataset(task.dataset_manifest, task, data_dir=data_dir)
    for w in dataset.warnings:
        print(f"WARNING: {w}")
    _check_held_out_denied(test_policy, task, dataset, args)  # D-03(d): before any run dir or bag

    # ---- run directory ---------------------------------------------------------
    stamp = time.strftime("%Y%m%d-%H%M%S")
    try:
        run_dir = assert_run_dir_allowed(_resolve(base, cfg["output_dir"]) / f"{cfg['run_name']}-{stamp}")
    except PathConfigError as exc:  # RunDirError is a subclass
        raise CliError(EXIT_CONFIG, str(exc)) from None
    try:
        run_dir.mkdir(parents=True, exist_ok=False)
    except FileExistsError:
        raise CliError(EXIT_INTEGRITY, "The run directory already exists; refusing to overwrite it.") from None
    (run_dir / "config.yaml").write_bytes(cfg_bytes)

    # ---- split -------------------------------------------------------------------
    split = make_split(dataset, SplitConfig(**cfg.get("split", {})))
    split_info = split.describe(dataset)
    split_bytes = json.dumps(split_info, indent=2).encode("utf-8")
    (run_dir / "split.json").write_bytes(split_bytes)
    for w in split.warnings:
        print(f"WARNING: {w}")

    # ---- selectors + context -----------------------------------------------------
    patch_signature = cfg["features"].get("patch_extraction")
    selectors = tuple(
        _build_selector({**entry, "patch_extraction": patch_signature}, base, provenance)
        for entry in encoder_entries
    )
    ctx = TrainingContext(
        task=task,
        dataset=dataset,
        processed_dir=_resolve(base, cfg["processed_dir"]),
        selectors=selectors,
        training_config=training_config,
        architecture=architecture,
        model_overrides=model_overrides,
        provenance=provenance,
        model_version=str(cfg.get("model_version", "1.0.0")),
        missing_features=cfg.get("missing_features", "error"),
        encoder_roles=encoder_roles,
    )

    config_sha = hashlib.sha256(cfg_bytes).hexdigest()
    run_id = make_run_id("train", config_sha)
    split_meta = {k: v for k, v in split_info.items() if k != "partitions"} | {
        p: {kk: vv for kk, vv in d.items() if kk != "slide_ids"} for p, d in split_info["partitions"].items()
    }

    test_metrics: dict[str, Any] | None = None
    test_preds: list[dict[str, Any]] = []
    refusal: TestAccessRefused | None = None
    eval_failure: Exception | None = None  # held-out evaluation failed AFTER the lock granted an access
    try:
        _preflight_features(ctx, {"train": split.train, "val": split.val, "test": split.test})
        with gpu_session(
            device=training_config.device,
            mode=lease_mode,
            holder_kind="cli",
            holder_id=f"train_mil:{os.getpid()}",
            purpose="training",
            wait_s=lease_wait_s,
            ollama_host=ollama_host,
            min_free_bytes=int(min_free_gib * 1024**3),
        ) as session:
            output = run_training(
                ctx,
                train_ids=split.train,
                val_ids=split.val,
                eval_sets={"train": split.train, "val": split.val},
                out_dir=run_dir,
                model_id=cfg["model_id"],
                training_meta={"run_dir": run_dir.name, "split": split_meta},
            )
            contract = output.contract
            device = output.report["device"]["device"]

            # ---- held-out test gate (D-43) -----------------------------------------
            if split.test:
                status, access, grant, refusal = _test_gate(
                    task.task_id, list(split.test), weights_sha256=contract.weights_sha256, run_id=run_id,
                    provenance=provenance, new_access=args.new_test_access, reason=args.reason,
                    confirm_first_access=args.confirm_test_access,
                )
                if grant is not None:
                    try:
                        test_metrics, test_preds = evaluate_ids(ctx, output.model, split.test, device=device)
                        write_test_access_record(run_dir, grant)
                    except Exception as exc:  # noqa: BLE001 - the access is burned: keep report + manifest (WR-03)
                        test_metrics, test_preds = None, []
                        status = "granted_evaluation_failed"
                        access = {**access, "status": status, "eval_error": type(exc).__name__}
                        eval_failure = exc
            else:
                status, access = "no_test_set", {
                    "status": "no_test_set", "count": 0, "access_index": None, "is_new": False,
                    "test_set_sha256": None, "lock_file_rel": None, "reason_code": None,
                }
            lease_summary = session.summary()
    except GpuBusyError as exc:
        raise CliError(
            GPU_BUSY_EXIT_CODE, str(exc),
            {"error": "gpu_busy", "reason": exc.reason, "message": str(exc)},
        ) from None
    except MissingFeaturesError as exc:
        raise CliError(
            EXIT_MISSING_FEATURES, str(exc),
            {"error": "missing_features", "n_missing": exc.n_missing, "message": str(exc)},
        ) from None
    except FeatureIdentityError:
        raise CliError(
            EXIT_INTEGRITY,
            "Selected feature caches mix encoders or patch definitions; tighten 'features' in the config.",
        ) from None
    except GpuLeaseConfigError as exc:
        raise CliError(EXIT_CONFIG, str(exc)) from None
    except TrainingDivergedError as exc:  # a RuntimeError: must never reach the config handler below
        raise CliError(
            EXIT_ITEMS_FAILED, str(exc),
            {"error": "training_diverged", "stage": exc.stage, "message": str(exc)},
        ) from None
    except ValueError as exc:  # e.g. empty train/val partitions after feature selection
        raise CliError(EXIT_CONFIG, str(exc)) from None
    if status == "locked_not_evaluated":
        print("NOTE: the held-out test set was not evaluated (real data, first access needs --confirm-test-access).")
    print(access_count_line(access["count"]))

    metrics = {
        "train": output.metrics["train"],
        "val": output.metrics["val"],
        "test": test_metrics,
        "note": "train = fit to training data (not generalization); val = model selection; "
                "test = held-out, evaluated once after selection.",
    }
    predictions = {"train": output.predictions["train"], "val": output.predictions["val"], "test": test_preds}
    report = {
        "schema": REPORT_SCHEMA,
        "run": run_dir.name,
        "provenance": provenance,
        "task": public_task_dict(task),
        "dataset": dataset.summary(),
        "split": split_info,
        "feature_selection": output.report["feature_selection"],
        "encoder": contract.encoder,
        "encoders": output.report["encoders"],
        "architecture": output.report["architecture"],
        "patch_extraction": contract.patch_extraction,
        "model_config": output.report["model_config"],
        "training_config": output.report["training_config"],
        "device": output.report["device"],
        "history": output.history,
        "best_epoch": output.best_epoch,
        "selection_metric": output.report["selection_metric"],
        "class_weights_note": output.report["class_weights_note"],
        "metrics": metrics,
        "predictions": predictions,
        "test_access": {k: v for k, v in access.items() if k != "reason_code"} | {"status": status},
        "warnings": dataset.warnings + split.warnings,
        "software": software_versions(),
        "checkpoint": f"checkpoint/{contract.model_id}",
    }
    (run_dir / "report.json").write_text(json.dumps(report, indent=2))

    write_run_manifest(
        run_dir,
        run_id=run_id,
        kind="train",
        honesty_level=honesty_level_for(provenance),
        config_path=cfg_path,
        config_sha256=config_sha,
        data={"task_id": task.task_id, "dataset_sha256": dataset.sha256, "source": task.dataset_manifest.name},
        split={
            "kind": "single",
            "sha256": hashlib.sha256(split_bytes).hexdigest(),
            "test_set_sha256": access["test_set_sha256"],
        },
        models=[{"model_id": contract.model_id, "role": "trained", "weights_sha256": contract.weights_sha256}],
        encoders=output.report["encoders"],
        seeds={"split": split.seed, "training": training_config.seed},
        gpu_lease=lease_summary,
        test_access={"status": status, "test_access_count": access["count"],
                     "test_set_sha256": access["test_set_sha256"]},
    )

    print(json.dumps({
        "run_dir": str(run_dir),
        "best_epoch": output.best_epoch,
        "val": _headline(metrics["val"]),
        "test": _headline(test_metrics),
        "test_access": report["test_access"],
        "resolved_paths": resolved_paths_summary(run_dir=run_dir, gpu_lock=gpu_lock_path()),
    }, indent=2))
    if eval_failure is not None:
        if isinstance(eval_failure, MissingFeaturesError):
            raise CliError(
                EXIT_MISSING_FEATURES, str(eval_failure),
                {"error": "missing_features", "n_missing": eval_failure.n_missing, "message": str(eval_failure)},
            )
        reason = type(eval_failure).__name__
        message = (
            f"Held-out test evaluation failed after the access was granted ({reason}); "
            "report.json and run_manifest.json record the access."
        )
        raise CliError(
            EXIT_INTEGRITY, message,
            {"error": "test_evaluation_failed", "reason": reason, "message": message},
        )
    if refusal is not None and status == "refused":
        print(json.dumps({"error": "test_access_refused", "reason": access["reason_code"],
                          "message": str(refusal)}), file=sys.stderr)
        return EXIT_TEST_REFUSED
    return EXIT_OK


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", required=True, type=Path)
    add_gpu_lease_arguments(ap, default_min_free_gib=DEFAULT_MIN_FREE_VRAM_GIB)
    # None = "not given on the command line", so the config's ``lease:`` block can apply.
    ap.set_defaults(gpu_lease=None, lease_wait_s=None, ollama_host=None, min_free_vram_gib=None)
    ap.add_argument("--new-test-access", action="store_true",
                    help="allow a NEW held-out test access for a new checkpoint (needs --reason)")
    ap.add_argument("--reason", default=None, help="why a new held-out test access is justified")
    ap.add_argument("--confirm-test-access", action="store_true",
                    help="confirm the FIRST held-out test access on real (labelled) data")
    args = ap.parse_args(argv)
    try:
        return _run(args)
    except CliError as exc:
        print(json.dumps(exc.payload) if exc.payload is not None else str(exc), file=sys.stderr)
        return exc.code


if __name__ == "__main__":
    sys.exit(main())
