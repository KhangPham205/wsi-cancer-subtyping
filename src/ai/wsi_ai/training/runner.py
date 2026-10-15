"""The reusable training seam: one call trains, evaluates the requested sets and writes a 1.1 contract.

``run_training`` is the single path every consumer uses (Phase 7 CV folds and refit, Phase 9 variants,
``experiments/train_mil.py``). A consumer describes WHAT to train with a :class:`TrainingContext`
(task, labelled dataset, feature selectors, training recipe, architecture, model overrides) and which
slide ids play which role; the runner resolves the bags, trains through
:func:`wsi_ai.training.trainer.train_mil`, evaluates exactly the sets it was given, and saves a
validated format-1.1 checkpoint with a path-free task block.

Held-out access stays with the caller: ``run_training`` never evaluates a set it was not handed.

``TrainingContext`` is a frozen dataclass designed for subclassing. Every consumer context MUST be
declared ``@dataclass(frozen=True)`` and may only add fields that have defaults (Python raises
``TypeError`` for a non-frozen dataclass inheriting from a frozen one, and for a non-default field
after defaulted ones). ``run_training`` and ``evaluate_ids`` read only the base fields.

The paper-default recipe (``experiments/configs/train_paper_defaults.yaml``, R-11) is loaded with
:func:`load_training_defaults` and combined with a run's overrides by :func:`merge_training_config`;
the learning rate has no default there and must be supplied explicitly.
"""

from __future__ import annotations

import dataclasses
import json
import statistics
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType
from typing import Any

import torch
import yaml

from wsi_ai.evaluation.metrics import NonFiniteProbabilitiesError
from wsi_ai.features.encoder_specs import ENCODER_SPECS
from wsi_ai.features.feature_store import FEATURE_ALGORITHM, FEATURE_ALGORITHM_VERSION
from wsi_ai.models.checkpoint import (
    ENCODER_IDENTITY_KEYS,
    PROVENANCE_TRAINED,
    CheckpointContract,
    CheckpointError,
    patch_signature,
    save_checkpoint,
    software_versions,
)
from wsi_ai.tasks.labels import LabeledDataset
from wsi_ai.tasks.splits import assert_partitions_disjoint
from wsi_ai.tasks.task_config import TaskConfig, public_task_dict
from wsi_ai.training.bag_dataset import BagRecord, FeatureBagDataset, FeatureSelector, resolve_bags
from wsi_ai.training.trainer import TrainingConfig, TrainingConfigError, evaluate_bags, train_mil

DEFAULTS_SCHEMA = "train-defaults/1.0"
MISSING_FEATURES_MODES = ("error", "skip")
CLASS_WEIGHTS_NOTE = "val loss uses the training-fold class weights"


class MissingFeaturesError(RuntimeError):
    """Some slides have no compatible feature cache. The message carries a count only (SF-6)."""

    def __init__(self, n_missing: int, missing: Mapping[str, Sequence[str]]) -> None:
        self.n_missing = int(n_missing)
        self.missing = {k: list(v) for k, v in missing.items()}
        super().__init__(
            f"{self.n_missing} slide(s) have no compatible feature cache "
            "(run experiments/prepare_features.py, or set missing_features: skip)"
        )


class FeatureIdentityError(RuntimeError):
    """The selected bags mix encoder identities or patch definitions."""


class TrainingDivergedError(RuntimeError):
    """The model produced non-finite probabilities (05-REVIEW WR-02).

    ``stage`` is ``"training"`` (a validation pass during training) or ``"evaluation"`` (the
    post-selection evaluation of an eval set). The message carries the stage only, never a slide id;
    nothing is saved when this is raised. It is a runtime failure of one training item, not a
    configuration error (CLIs exit 1, not 2).
    """

    def __init__(self, stage: str) -> None:
        self.stage = stage
        super().__init__(f"training diverged: non-finite probabilities during {stage}")


@dataclass(frozen=True)
class TrainingContext:
    """Everything that describes a training run except the slide-id roles. Subclass with
    ``@dataclass(frozen=True)`` and defaulted fields only."""

    task: TaskConfig
    dataset: LabeledDataset
    processed_dir: Path
    selectors: tuple[FeatureSelector, ...]
    training_config: TrainingConfig
    architecture: str = "abmil"
    model_overrides: Mapping[str, Any] = field(default_factory=lambda: MappingProxyType({}))
    provenance: str = PROVENANCE_TRAINED
    model_version: str = "1.0.0"
    extraction_ids: Mapping[str, str] | None = None
    missing_features: str = "error"  # "error" | "skip"
    encoder_roles: tuple[str, ...] | None = None  # default ("primary",) or ("part0", "part1", ...)


@dataclass
class TrainingRunOutput:
    checkpoint_dir: Path
    contract: CheckpointContract
    model: Any  # torch.nn.Module, eval mode, on CPU
    report: dict[str, Any]
    predictions: dict[str, list[dict[str, Any]]]
    metrics: dict[str, dict[str, Any] | None]
    history: list[dict[str, Any]]
    best_epoch: int
    stopped_early: bool
    epoch_seconds: float | None  # median over the history


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def _part_manifests(bag: BagRecord) -> list[dict[str, Any]]:
    return [p.feature_manifest for p in bag.parts] if bag.parts else [bag.feature_manifest]


def _part_dims(bag: BagRecord) -> list[int]:
    return [p.embedding_dim for p in bag.parts] if bag.parts else [bag.embedding_dim]


def _part_identity(manifest: Mapping[str, Any]) -> dict[str, Any]:
    ident = manifest.get("identity", {})
    return {k: ident[k] for k in ENCODER_IDENTITY_KEYS}


def _patch_sig(bag: BagRecord) -> dict[str, Any]:
    return patch_signature(bag.feature_manifest["source_patch_manifest"]["extraction_config"])


def _resolve(ctx: TrainingContext, ids: Sequence[str]) -> tuple[list[BagRecord], list[str], list[str]]:
    return resolve_bags(
        ctx.processed_dir, ctx.dataset, list(ids), list(ctx.selectors), extraction_ids=ctx.extraction_ids
    )


def _headline(m: Mapping[str, Any] | None) -> dict[str, Any] | None:
    if m is None:
        return None
    return {k: m.get(k) for k in ("n_samples", "accuracy", "macro_f1", "macro_auroc")}


def _evaluate_bags(ctx: TrainingContext, model, bags: list[BagRecord], device):
    if not bags:
        return None, []
    metrics, preds, _ = evaluate_bags(model, FeatureBagDataset(bags), device, ctx.task.class_names)
    return metrics, preds


def evaluate_ids(
    ctx: TrainingContext, model, slide_ids: Sequence[str], *, device: str = "cpu"
) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    """Evaluate ``model`` on the full bags of ``slide_ids`` (resolved with the context's selectors/pins)."""
    if ctx.missing_features not in MISSING_FEATURES_MODES:
        raise ValueError(f"missing_features must be one of {list(MISSING_FEATURES_MODES)}.")
    bags, missing, _ = _resolve(ctx, slide_ids)
    if missing and ctx.missing_features == "error":
        raise MissingFeaturesError(len(missing), {"evaluate": missing})
    dev = torch.device(device)
    model.to(dev)
    try:
        return _evaluate_bags(ctx, model, bags, dev)
    except NonFiniteProbabilitiesError as exc:
        raise TrainingDivergedError("evaluation") from exc


def _roles(ctx: TrainingContext, n_parts: int) -> list[str]:
    if ctx.encoder_roles is not None:
        roles = list(ctx.encoder_roles)
        if len(roles) != n_parts:
            raise ValueError(f"encoder_roles has {len(roles)} entries but the bags have {n_parts} feature part(s).")
        return roles
    return ["primary"] if n_parts == 1 else [f"part{k}" for k in range(n_parts)]


def _check_sets(
    train_ids: Sequence[str],
    val_ids: Sequence[str],
    eval_sets: Mapping[str, Sequence[str]],
    dataset: LabeledDataset,
) -> None:
    """Refuse set layouts that would train or select on evaluation data (05-REVIEW CR-02, WR-02, WR-05).

    Slide level: ``eval_sets["train"]`` / ``eval_sets["val"]`` must be the training / selection ids;
    train and val must be disjoint; any other eval set is either an exact copy of train or val (e.g.
    Phase 7's ``inner_val``) or disjoint from both. Patient level (WR-05): the DISTINCT partitions
    (train, val and every eval set that is neither of them) must not share a patient, so a patient
    with one slide in training and another in an evaluation set is refused
    (:class:`~wsi_ai.tasks.splits.PatientLeakageError`). Site-level separation is the CV splitter's
    business (``check_sites=False``). Messages carry counts, set names and ``pat_`` keys, never slide
    ids or raw patient ids.
    """
    train, val = set(train_ids), set(val_ids)
    for name, ref in (("train", train), ("val", val)):
        if name in eval_sets and set(eval_sets[name]) != ref:
            raise ValueError(f"eval_sets['{name}'] must equal {name}_ids; pass other ids under another name.")
    if overlap := len(train & val):
        raise ValueError(f"train_ids and val_ids share {overlap} slide(s).")
    distinct: dict[str, Sequence[str]] = {"train": train_ids, "val": val_ids}
    for name, ids in eval_sets.items():
        ids_set = set(ids)
        if ids_set in (train, val):
            continue
        if overlap := len(ids_set & (train | val)):
            raise ValueError(f"eval_sets['{name}'] shares {overlap} slide(s) with train_ids/val_ids.")
        distinct[f"eval:{name}"] = ids
    assert_partitions_disjoint(distinct, dataset, check_sites=False)


# --------------------------------------------------------------------------- #
# run_training
# --------------------------------------------------------------------------- #
def run_training(
    ctx: TrainingContext,
    *,
    train_ids: Sequence[str],
    val_ids: Sequence[str],
    eval_sets: Mapping[str, Sequence[str]],
    out_dir: Path,
    model_id: str,
    seed: int | None = None,
    learning_rate: float | None = None,
    training_meta: Mapping[str, Any] | None = None,
    calibration: Mapping[str, Any] | None = None,
    log: Callable[[str], None] = print,
) -> TrainingRunOutput:
    """Train on ``train_ids`` (selection on ``val_ids``), evaluate each ``eval_sets`` entry once, save a 1.1 checkpoint.

    The set layout is refused when it leaks at slide or patient level (:func:`_check_sets`). The
    optional ``calibration`` mapping is the refit's temperature block (D-28/D-29); it is validated by
    :meth:`CheckpointContract.validate` before anything is written (a ``fitted_on`` that names a test
    set is refused) and lands in the one ``checkpoint.json`` this call saves. ``None`` keeps the
    uncalibrated contract shape.
    """
    if ctx.missing_features not in MISSING_FEATURES_MODES:
        raise ValueError(f"missing_features must be one of {list(MISSING_FEATURES_MODES)}.")
    task = ctx.task
    _check_sets(train_ids, val_ids, eval_sets, ctx.dataset)

    # ---- resolve bags for every set --------------------------------------------------
    sets: dict[str, Sequence[str]] = {"train": train_ids, "val": val_ids, **dict(eval_sets)}
    bags: dict[str, list[BagRecord]] = {}
    missing_all: dict[str, list[str]] = {}
    notes: list[str] = []
    for name, ids in sets.items():
        found, missing, n = _resolve(ctx, ids)
        bags[name], missing_all[name] = found, missing
        notes.extend(n)
    n_missing = sum(len(v) for v in missing_all.values())
    if n_missing:
        if ctx.missing_features == "error":
            raise MissingFeaturesError(n_missing, missing_all)
        log(f"WARNING: {n_missing} slide(s) have no compatible feature cache - skipped as configured.")
    if not bags["train"] or not bags["val"]:
        raise ValueError("Training and validation sets need at least one slide with features.")

    # ---- identity / patch-signature consistency (generalises train_mil.py:149-156) -----
    all_bags = [b for name in sets for b in bags[name]]
    identities = {
        json.dumps([_part_identity(m) for m in _part_manifests(b)], sort_keys=True) for b in all_bags
    }
    signatures = {json.dumps(_patch_sig(b), sort_keys=True) for b in all_bags}
    if len(identities) != 1 or len(signatures) != 1:
        raise FeatureIdentityError(
            "Selected feature caches mix encoders or patch definitions; tighten the feature selectors."
        )
    part_identities: list[dict[str, Any]] = json.loads(identities.pop())
    patch_sig = json.loads(signatures.pop())
    dims = _part_dims(all_bags[0])
    embedding_dim = sum(dims)
    roles = _roles(ctx, len(dims))

    # ---- train -----------------------------------------------------------------------
    cfg = ctx.training_config
    overrides: dict[str, Any] = {}
    if seed is not None:
        overrides["seed"] = seed
    if learning_rate is not None:
        overrides["learning_rate"] = learning_rate
    if overrides:
        cfg = dataclasses.replace(cfg, **overrides)
    model_config: dict[str, Any] = {"in_dim": embedding_dim, "num_classes": task.num_classes, **dict(ctx.model_overrides)}
    train_ds = FeatureBagDataset(bags["train"], training=True, max_instances=cfg.max_instances_train, seed=cfg.seed)
    val_ds = FeatureBagDataset(bags["val"])
    log(
        f"Training {ctx.architecture} on {len(train_ds)} slides (val {len(val_ds)}), "
        f"embedding_dim={embedding_dim}, classes={task.class_names}"
    )
    try:
        result = train_mil(model_config, train_ds, val_ds, cfg, task.class_names, log, architecture=ctx.architecture)
    except NonFiniteProbabilitiesError as exc:
        raise TrainingDivergedError("training") from exc

    # ---- evaluate each requested set once, after selection ------------------------------
    device = next(result.model.parameters()).device
    metrics: dict[str, dict[str, Any] | None] = {}
    predictions: dict[str, list[dict[str, Any]]] = {}
    try:
        for name in eval_sets:
            metrics[name], predictions[name] = _evaluate_bags(ctx, result.model, bags[name], device)
    except NonFiniteProbabilitiesError as exc:
        raise TrainingDivergedError("evaluation") from exc

    # ---- contract ---------------------------------------------------------------------
    encoders = []
    for k, ident in enumerate(part_identities):
        spec = ENCODER_SPECS.get(ident["encoder_id"])
        encoders.append({
            "role": roles[k],
            **ident,
            "embedding_dim": dims[k],
            "license": spec.license if spec is not None else None,
        })
    training: dict[str, Any] = {
        "dataset": ctx.dataset.summary(),
        "selection_metric": result.selection_metric,
        "best_epoch": result.best_epoch,
        "best_value": result.best_value,
        "stopped_early": result.stopped_early,
        "config": cfg.to_dict(),
        "class_weights": result.class_weights,
        "val_metrics": _headline(result.val_metrics),
    }
    if training_meta:
        training.update(dict(training_meta))
    contract = CheckpointContract(
        model_id=model_id,
        model_version=ctx.model_version,
        architecture=ctx.architecture,
        model_config=model_config,
        task=public_task_dict(task),
        embedding_dim=embedding_dim,
        encoder={k: encoders[0][k] for k in ENCODER_IDENTITY_KEYS},
        patch_extraction=patch_sig,
        feature_algorithm={"name": FEATURE_ALGORITHM, "version": FEATURE_ALGORITHM_VERSION},
        training=training,
        software=software_versions(),
        provenance=ctx.provenance,
        encoders=encoders,
        calibration=dict(calibration) if calibration is not None else None,
    )
    errors = contract.validate()
    if errors:
        raise CheckpointError("Refusing to save invalid contract: " + "; ".join(errors))
    model = result.model.cpu()
    model.eval()
    checkpoint_dir = Path(out_dir) / "checkpoint" / model_id
    save_checkpoint(checkpoint_dir, contract, model)

    epoch_times = [r["epoch_seconds"] for r in result.history if r.get("epoch_seconds") is not None]
    report: dict[str, Any] = {
        "history": result.history,
        "best_epoch": result.best_epoch,
        "selection_metric": result.selection_metric,
        "training_config": cfg.to_dict(),
        "model_config": model_config,
        "device": result.device,
        "class_weights": result.class_weights,
        "class_weights_note": CLASS_WEIGHTS_NOTE,
        "architecture": ctx.architecture,
        "encoders": encoders,
        "feature_selection": {
            "selectors": [s.to_dict() for s in ctx.selectors],
            "selector": ctx.selectors[0].to_dict(),
            "notes": notes,
            "missing": missing_all,
            "feature_ids": {b.slide_id: b.feature_id for b in all_bags},
        },
        "metrics": metrics,
        "predictions": predictions,
    }
    return TrainingRunOutput(
        checkpoint_dir=checkpoint_dir,
        contract=contract,
        model=model,
        report=report,
        predictions=predictions,
        metrics=metrics,
        history=result.history,
        best_epoch=result.best_epoch,
        stopped_early=result.stopped_early,
        epoch_seconds=float(statistics.median(epoch_times)) if epoch_times else None,
    )


# --------------------------------------------------------------------------- #
# Paper-default recipe (D-29, R-11)
# --------------------------------------------------------------------------- #
def load_training_defaults(path: Path) -> dict[str, Any]:
    """Load ``train-defaults/1.0``; refuse unknown ``training`` keys."""
    data = yaml.safe_load(Path(path).read_text())
    if not isinstance(data, dict):
        raise TrainingConfigError("The training defaults file must be a mapping.")
    if data.get("schema") != DEFAULTS_SCHEMA:
        raise TrainingConfigError(f"Training defaults schema must be '{DEFAULTS_SCHEMA}', got {data.get('schema')!r}.")
    if not isinstance(data.get("required_overrides", []), list):
        raise TrainingConfigError("required_overrides must be a list.")
    _check_training_keys(data.get("training") or {})
    return data


def _check_training_keys(training: Mapping[str, Any]) -> None:
    known = {f.name for f in dataclasses.fields(TrainingConfig)}
    unknown = sorted(set(training) - known)
    if unknown:
        raise TrainingConfigError(f"Unknown training keys {unknown}; allowed: {sorted(known)}.")


def merge_training_config(
    defaults: Mapping[str, Any], overrides: Mapping[str, Any]
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Return ``(training, model)``: the defaults updated by ``overrides``.

    Every ``required_overrides`` key must be present in ``overrides["training"]`` (so the dataclass
    default learning rate can never apply silently); unknown training keys are refused.
    """
    over_training = dict(overrides.get("training") or {})
    _check_training_keys(over_training)
    missing = [k for k in defaults.get("required_overrides", []) if k not in over_training]
    if missing:
        raise TrainingConfigError(f"The run config must set {missing} under training: (no default is applied).")
    training = {**dict(defaults.get("training") or {}), **over_training}
    _check_training_keys(training)
    model = {**dict(defaults.get("model") or {}), **dict(overrides.get("model") or {})}
    return training, model
