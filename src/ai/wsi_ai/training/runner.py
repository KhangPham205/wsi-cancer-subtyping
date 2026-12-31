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

import copy
import dataclasses
import json
import os
import statistics
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType
from typing import Any

import torch
import yaml

from wsi_ai.evaluation.metrics import NonFiniteProbabilitiesError
from wsi_ai.evaluation.refit_rule import RefitRuleError, refit_training_overrides, validate_refit_block
from wsi_ai.evaluation.test_lock import TestAccessRefused, TestLock
from wsi_ai.features.encoder_specs import ENCODER_SPECS
from wsi_ai.features.feature_store import FEATURE_ALGORITHM, FEATURE_ALGORITHM_VERSION, list_feature_caches
from wsi_ai.models.checkpoint import (
    ENCODER_IDENTITY_KEYS,
    PROVENANCE_TRAINED,
    CheckpointContract,
    CheckpointError,
    patch_signature,
    save_checkpoint,
    software_versions,
)
from wsi_ai.models.factory import supported_architectures
from wsi_ai.privacy import assert_public_payload_clean
from wsi_ai.runtime.gpu_lease import GpuLeaseConfigError, lease_required
from wsi_ai.tasks.labels import LabeledDataset
from wsi_ai.tasks.splits import assert_partitions_disjoint, test_set_sha256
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


def architecture_requires_coords(architecture: str, model_config: Mapping[str, Any] | None = None) -> bool:
    """True iff the model of ``architecture`` needs grid coordinates (19-S1 D3).

    v1 ABMIL and dual-path declare nothing, so their datasets stay coordinate-free and byte-identical. The shared
    ``context_mil`` base (ADR-74) takes the flag from its mixer (``model_config["mixer"]``, default ``identity``):
    ``mamba`` needs grid cells, ``identity`` does not. Any other context model declares ``requires_coords`` on its class.
    """
    from wsi_ai.models import factory
    from wsi_ai.models.checkpoint import CONTEXT_MIL_ARCHITECTURE

    if architecture == CONTEXT_MIL_ARCHITECTURE:
        from wsi_ai.models.mixers import mixer_class

        return bool(mixer_class(str((model_config or {}).get("mixer", "identity"))).requires_coords)

    entry = factory.ARCHITECTURES.get(architecture)
    if entry is None:
        return False
    module_name, _, attribute = entry[0].partition(":")
    import importlib

    return bool(getattr(getattr(importlib.import_module(module_name), attribute), "requires_coords", False))


def _evaluate_bags(ctx: TrainingContext, model, bags: list[BagRecord], device):
    if not bags:
        return None, []
    # decided by the model being evaluated, not by the context: evaluate_ids accepts any model (TV3 review, 20A).
    # v1 ABMIL/dual-path declare nothing -> False, so their datasets stay coordinate-free and byte-identical.
    with_coords = bool(getattr(model, "requires_coords", False))
    metrics, preds, _ = evaluate_bags(model, FeatureBagDataset(bags, with_coords=with_coords), device, ctx.task.class_names)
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
    uncalibrated contract shape. A ``training_meta["refit"]`` mapping (the D-29 ``training.refit`` block of
    :func:`run_refit`) is completed with the result's ``best_epoch`` and ``stopped_early``, which are only
    known after training; the caller's mapping is never mutated.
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
    # coords only for a model that declares requires_coords (19-S1 D3); v1 ABMIL/dual-path stay coordinate-free.
    if ctx.architecture == "context_mil":
        from wsi_ai.models.context_mil import ContextMILConfig

        model_config = ContextMILConfig.from_dict(model_config).to_dict()  # record defaults (e.g. max_full_bag), 20A
    with_coords = architecture_requires_coords(ctx.architecture, model_config)
    train_ds = FeatureBagDataset(bags["train"], training=True, max_instances=cfg.max_instances_train, seed=cfg.seed,
                                 with_coords=with_coords)
    val_ds = FeatureBagDataset(bags["val"], with_coords=with_coords)
    log(
        f"Training {ctx.architecture} on {len(train_ds)} slides (val {len(val_ds)}), "
        f"embedding_dim={embedding_dim}, classes={task.class_names}"
    )
    try:
        result = train_mil(model_config, train_ds, val_ds, cfg, task.class_names, log, architecture=ctx.architecture)
    except NonFiniteProbabilitiesError as exc:
        raise TrainingDivergedError("training") from exc
    if bool(getattr(result.model, "requires_coords", False)) != with_coords:
        raise ValueError(f"{ctx.architecture}: the training datasets were built with with_coords={with_coords}, "
                         f"but the trained model declares requires_coords={bool(result.model.requires_coords)}.")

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
        refit_meta = training.get("refit")
        if isinstance(refit_meta, Mapping):  # D-29: only known after training (07-18)
            training["refit"] = {
                **dict(refit_meta), "best_epoch": result.best_epoch, "stopped_early": result.stopped_early,
            }
    context_flags = {}
    if ctx.architecture == "context_mil":
        context_flags = {
            "requires_coords": result.model.requires_coords,
            "coord_unit": result.model.coord_unit,
            "ordering": result.model.ordering,
            "supports_exact_contribution": result.model.supports_exact_contribution,
            "permutation_invariant": result.model.permutation_invariant,
        }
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
        **context_flags,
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
# Phase 7/9 CV unit (D-15, D-16, D-19): one fold model through the SAME run_training seam
# --------------------------------------------------------------------------- #
CV_UNIT_REPORT_SCHEMA = "cv-unit-report/1.0"
CV_UNIT_SEED_BASE = 1337
_CV_PROVENANCE_KEYS = ("cv_split_sha256", "test_set_sha256", "eval_protocol_sha256")


@dataclass(frozen=True)
class CVContext(TrainingContext):
    """A :class:`TrainingContext` for CV units (D-15).

    The only added fields are ``cfg``, ``test_ids``, ``test_policy`` and ``lease``; ``model_config`` is a
    read-only alias of ``model_overrides`` (never a second field, so ``CVContext(model_config=...)`` is a
    ``TypeError``). ``cfg`` carries the provenance a unit records: ``cv_provenance`` (the three shas
    ``cv_split_sha256``, ``test_set_sha256``, ``eval_protocol_sha256``), ``config_sha256``, ``variant``
    (default ``V0``) and optionally ``ablation``. ``lease`` is the caller's held GPU lease (D-16).
    """

    cfg: Mapping[str, Any] = field(default_factory=lambda: MappingProxyType({}))
    test_ids: frozenset[str] = frozenset()
    test_policy: str = "locked"  # "locked" | "evaluate" (D-03)
    lease: Any = None

    @property
    def model_config(self) -> Mapping[str, Any]:
        return self.model_overrides


# --------------------------------------------------------------------------- #
# Phase 9 variants (D-25, XR-03): the one shared runner, only the overrides differ
# --------------------------------------------------------------------------- #
VARIANT_CFG_KEYS = frozenset({"variant", "ablation", "config_sha256"})
_DERIVED_MODEL_KEYS = ("in_dim", "num_classes")


def variant_context(
    base: CVContext,
    *,
    architecture: str,
    selectors: Sequence[FeatureSelector],
    encoder_roles: Sequence[str],
    model_overrides: Mapping[str, Any],
    cfg_updates: Mapping[str, Any],
) -> CVContext:
    """A per-variant :class:`CVContext`: ``base`` with only the variant's own fields replaced (D-25, XR-03).

    The result goes through the same :func:`run_cv_unit` / :func:`run_refit` / :func:`run_training` as the
    Phase 7 V0 context; it differs from ``base`` in ``architecture``, ``selectors``, ``encoder_roles``,
    ``model_overrides`` and the ``cfg`` keys ``variant``, ``ablation`` and ``config_sha256`` only. Refused
    with ``ValueError`` (before anything is built): a ``base`` whose ``test_policy`` is not ``"locked"`` or
    whose ``test_ids`` are empty (a variant must never train through an unguarded context, 07-REVIEW WR-02);
    an architecture outside :func:`~wsi_ai.models.factory.supported_architectures`; ``model_overrides`` that
    carry ``in_dim`` or ``num_classes`` (the runner derives them from the pinned caches and the task, never
    from a config); ``cfg_updates`` keys other than ``variant``, ``ablation`` and ``config_sha256``; and
    ``encoder_roles`` whose length differs from ``selectors``.
    """
    if base.test_policy != "locked" or not base.test_ids:
        raise ValueError("variant_context needs a base context with test_policy 'locked' and non-empty test_ids.")
    if architecture not in supported_architectures():
        raise ValueError(f"architecture {architecture!r} is not one of {list(supported_architectures())}.")
    derived = sorted(k for k in _DERIVED_MODEL_KEYS if k in model_overrides)
    if derived:
        raise ValueError(f"model_overrides must not carry {derived}: they are derived from the caches and the task.")
    unknown = sorted(set(cfg_updates) - VARIANT_CFG_KEYS)
    if unknown:
        raise ValueError(f"cfg_updates keys {unknown} not allowed; allowed: {sorted(VARIANT_CFG_KEYS)}.")
    selector_tuple, roles = tuple(selectors), tuple(encoder_roles)
    if not selector_tuple or len(roles) != len(selector_tuple):
        raise ValueError("encoder_roles must have one entry per selector (and at least one selector).")
    cfg = {**dict(base.cfg), **copy.deepcopy(dict(cfg_updates))}
    return dataclasses.replace(
        base,
        architecture=architecture,
        selectors=selector_tuple,
        encoder_roles=roles,
        model_overrides=MappingProxyType(dict(model_overrides)),
        cfg=MappingProxyType(cfg),
    )


def selector_dims(
    processed_dir: Path, selectors: Sequence[FeatureSelector], slide_id: str, extraction_id: str
) -> tuple[int, ...]:
    """Each selector's ``embedding_dim`` from its cache manifest on the pinned extraction (D-25).

    Torch-free and light: only the feature-cache manifests are read, no embeddings are loaded. The newest
    matching cache of ``extraction_id`` is used per selector, in selector order, so ``branch_dims`` always
    come from the pinned caches and never from a config. A selector with no matching cache raises
    :class:`MissingFeaturesError` (a count only, no slide id in the message).
    """
    listed = [
        m for m in list_feature_caches(processed_dir, slide_id)
        if m.get("identity", {}).get("extraction_id") == extraction_id
    ]
    dims: list[int] = []
    missing: list[str] = []
    for k, sel in enumerate(selectors):
        match = next((m for m in listed if sel.matches(m)), None)  # newest first
        if match is None:
            missing.append(f"part{k}")
        else:
            dims.append(int(match["embedding_dim"]))
    if missing:
        raise MissingFeaturesError(len(missing), {"selector_dims": missing})
    return tuple(dims)


@dataclass(frozen=True)
class CVUnitSpec:
    """One outer-CV unit: ``variant`` x ``repeat`` x ``fold`` with its slide-id roles (from ``CVFold``)."""

    variant: str
    repeat: int
    fold: int
    train_ids: Sequence[str]
    inner_val_ids: Sequence[str]
    outer_val_ids: Sequence[str]
    seed: int
    learning_rate: float
    model_id: str
    unit_dir: Path


@dataclass
class CVUnitResult:
    report: dict[str, Any]
    oof_rows: list[dict[str, Any]]
    checkpoint_dir: Path
    best_epoch: int
    stopped_early: bool
    epoch_seconds: float | None
    unit_seconds: float


def unit_seed(repeat: int, fold: int, *, base: int = CV_UNIT_SEED_BASE) -> int:
    """``base + 100*repeat + fold`` with 0-based indices; identical across variants (equals ``CVFold.unit_seed``)."""
    return int(base) + 100 * int(repeat) + int(fold)


def _write_json_atomic(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".tmp{os.getpid()}")
    try:
        tmp.write_text(json.dumps(payload, indent=2, sort_keys=False) + "\n", encoding="utf-8")
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink()


def _cv_provenance(ctx: CVContext) -> dict[str, str]:
    prov = ctx.cfg.get("cv_provenance")
    if not isinstance(prov, Mapping) or any(not isinstance(prov.get(k), str) for k in _CV_PROVENANCE_KEYS):
        raise ValueError(f"ctx.cfg['cv_provenance'] must carry {list(_CV_PROVENANCE_KEYS)} (D-16).")
    return {k: prov[k] for k in _CV_PROVENANCE_KEYS}


def _oof_rows(spec: CVUnitSpec, ctx: CVContext, predictions: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """D-19 rows from the seam's ``outer_val`` predictions: ``patient_key`` only, never ``patient_id``."""
    by_slide = ctx.dataset.by_slide_id()
    rows: list[dict[str, Any]] = []
    for p in predictions:
        sample = by_slide[p["slide_id"]]
        rows.append({
            "repeat": spec.repeat,
            "fold": spec.fold,
            "slide_id": p["slide_id"],
            "patient_key": ctx.dataset.patient_key(sample),
            "site_id": sample.site_id,
            "true_index": p["true_index"],
            "true_label": p["true_label"],
            "logits": list(p["logits"]),
            "probabilities": dict(p["probabilities"]),
            "unit_model_id": spec.model_id,
            "seed": spec.seed,
            "lr": spec.learning_rate,
        })
    return rows


def _refuse_locked_test_ids(spec: CVUnitSpec, ctx: CVContext) -> None:
    """D-03(c): a locked test id must never reach a bag resolver. Reads the test lock, never acquires it."""
    _refuse_locked_ids(ctx, (*spec.train_ids, *spec.inner_val_ids, *spec.outer_val_ids))


TEST_POLICIES = ("locked", "evaluate")


def _refuse_locked_ids(ctx: CVContext, ids: Sequence[str]) -> None:
    """The D-03(c) guard over any collection of slide ids (CV units and the refit share it).

    Default-closed (07-REVIEW WR-02): an unknown ``test_policy`` and a ``"locked"`` context without
    ``test_ids`` are ``ValueError`` (an empty set would silently disable the guard); only an explicit
    ``"evaluate"`` skips it. A lock that cannot be read reports ``access_count`` -1 inside the
    ``TestAccessRefused`` instead of escaping as a configuration error.
    """
    if ctx.test_policy not in TEST_POLICIES:
        raise ValueError(f"unknown test_policy {ctx.test_policy!r}; expected one of {list(TEST_POLICIES)}.")
    if ctx.test_policy == "evaluate":
        return
    if not ctx.test_ids:
        raise ValueError("test_policy 'locked' needs ctx.test_ids (an empty set would disable the guard).")
    if set(ids).isdisjoint(ctx.test_ids):
        return
    try:
        count = TestLock(ctx.task.task_id, test_set_sha256(sorted(ctx.test_ids))).access_count()
    except (OSError, ValueError):
        count = -1
    raise TestAccessRefused(
        "a test slide id is in a CV unit's training or evaluation sets",
        reason_code="test_id_in_training_sets",
        access_count=count,
    )


def _require_caller_lease(ctx: CVContext) -> None:
    """D-16: a unit on the GPU runs under the caller's held lease; it never acquires one itself."""
    if lease_required(ctx.training_config.device, "auto", cuda_available=torch.cuda.is_available) and not (
        ctx.lease is not None and getattr(ctx.lease, "held", False)
    ):
        raise GpuLeaseConfigError("CV units on the GPU need the caller's lease (D-16).")


def run_cv_unit(spec: CVUnitSpec, ctx: CVContext, *, log: Callable[[str], None] = print) -> CVUnitResult:
    """Train and evaluate ONE CV unit through the Phase 5 seam (exactly one :func:`run_training` call).

    The unit trains on ``spec.train_ids``, selects on ``spec.inner_val_ids`` and evaluates ``train``,
    ``inner_val`` and ``outer_val``. OOF rows (D-19) come from the seam's ``outer_val`` predictions
    (prediction order of ``run_training``, i.e. sorted slide ids) and ``<unit_dir>/report.json``
    (``cv-unit-report/1.0``) is written atomically after the registry privacy profile accepts it.

    Guards, all before any training or file write: an empty ``outer_val_ids`` is a ``ValueError``; with
    ``ctx.test_policy == "locked"`` a test id in any role raises Phase 5 ``TestAccessRefused``
    (D-03(c); the lock is only read, never acquired); a device that needs the
    GPU lease without a held ``ctx.lease`` raises ``GpuLeaseConfigError``.

    The GPU lease is held per invocation by the CALLER (``run_cv.py``) and is never acquired or released
    here. ``TrainingDivergedError`` propagates; the CLI records the unit as diverged.
    """
    provenance = _cv_provenance(ctx)
    if not list(spec.outer_val_ids):
        raise ValueError("A CV unit needs a non-empty outer_val set.")
    _refuse_locked_test_ids(spec, ctx)
    _require_caller_lease(ctx)
    started = time.perf_counter()
    cv_meta = {"repeat": spec.repeat, "fold": spec.fold, "unit_seed": spec.seed, **provenance}
    training_meta: dict[str, Any] = {"cv": cv_meta}
    if ctx.cfg.get("ablation"):
        training_meta["ablation"] = copy.deepcopy(dict(ctx.cfg["ablation"]))
    output = run_training(
        ctx,
        train_ids=spec.train_ids,
        val_ids=spec.inner_val_ids,
        eval_sets={
            "train": spec.train_ids,
            "inner_val": spec.inner_val_ids,
            "outer_val": spec.outer_val_ids,
        },
        out_dir=spec.unit_dir,
        model_id=spec.model_id,
        seed=spec.seed,
        learning_rate=spec.learning_rate,
        training_meta=training_meta,
        log=log,
    )
    oof_rows = _oof_rows(spec, ctx, output.predictions["outer_val"])
    base = output.report
    unit_seconds = time.perf_counter() - started
    report: dict[str, Any] = {
        "schema": CV_UNIT_REPORT_SCHEMA,
        "unit": {
            "variant": ctx.cfg.get("variant", "V0"),
            "repeat": spec.repeat,
            "fold": spec.fold,
            "seed": spec.seed,
            "lr": spec.learning_rate,
        },
        "metrics": {name: output.metrics[name] for name in ("train", "inner_val", "outer_val")},
        "test": {"status": "locked"},
        "history": base["history"],
        "best_epoch": base["best_epoch"],
        "stopped_early": output.stopped_early,
        "selection_metric": base["selection_metric"],
        "training_config": base["training_config"],
        "model_config": base["model_config"],
        "device": base["device"],
        "class_weights": base["class_weights"],
        "class_weights_note": base["class_weights_note"],
        "architecture": base["architecture"],
        "encoders": base["encoders"],
        "feature_selection": base["feature_selection"],
        "epoch_seconds": output.epoch_seconds,
        "unit_seconds": unit_seconds,
        "checkpoint": {"model_id": spec.model_id, "weights_sha256": output.contract.weights_sha256},
        "config_sha256": ctx.cfg.get("config_sha256"),
    }
    report = json.loads(json.dumps(report))
    assert_public_payload_clean(report)
    _write_json_atomic(Path(spec.unit_dir) / "report.json", report)
    return CVUnitResult(
        report=report,
        oof_rows=oof_rows,
        checkpoint_dir=output.checkpoint_dir,
        best_epoch=output.best_epoch,
        stopped_early=output.stopped_early,
        epoch_seconds=output.epoch_seconds,
        unit_seconds=unit_seconds,
    )


# --------------------------------------------------------------------------- #
# Phase 7/9 refit (D-28, D-29): one model on the whole development set through the SAME seam
# --------------------------------------------------------------------------- #
def run_refit(
    ctx: CVContext,
    split: Any,
    *,
    model_id: str,
    learning_rate: float,
    seed: int = CV_UNIT_SEED_BASE,
    calibration: Mapping[str, Any],
    out_dir: Path,
    training_cv: Mapping[str, Any],
    refit_rule: Mapping[str, Any],
    refit_epochs: int,
    epochs_source: Mapping[str, Any],
    log: Callable[[str], None] = print,
) -> TrainingRunOutput:
    """Refit on ``split.refit.train`` through ONE :func:`run_training` call under the protocol-v3 rule.

    The rule (protocol v3, ADR-38; :mod:`wsi_ai.evaluation.refit_rule`) is exactly ``refit_epochs`` (E)
    epochs at the constant shared learning rate, no early stopping, and the final weights are kept. The
    context's training config is replaced by :func:`~wsi_ai.evaluation.refit_rule.refit_training_overrides`
    (epochs E, early-stopping patience E, no learning-rate scheduler, ``restore_best`` False); the CV path
    (:func:`run_cv_unit`) keeps its own recipe. ``split.refit.inner_val`` is evaluated for monitoring and for
    the chance-level guard only and selects nothing; callers evaluate
    :func:`~wsi_ai.evaluation.refit_rule.evaluate_refit_guard` on ``output.metrics``.

    ``refit_rule`` is the pre-registered ``cv.refit`` block of the protocol, ``refit_epochs`` the E derived from
    the variant's own CV run and ``epochs_source`` the (JSON-safe) record of where E came from. An invalid rule
    or ``E < 1`` raises :class:`~wsi_ai.evaluation.refit_rule.RefitRuleError` before anything is written, and so
    does a result whose history is not exactly E epochs long or that stopped early.

    ``split`` is the frozen :class:`~wsi_ai.tasks.splits.CrossValidationSplit` (only ``split.refit`` is read):
    Phase 7 builds no refit split of its own (D-28, R-41). The train set and the inner validation set are
    evaluated (``eval_sets`` ``train`` and ``inner_val``); no held-out set is ever evaluated. ``calibration``
    is the D-29 temperature block and ``training_cv`` the D-29 ``training.cv`` block assembled by the CLI;
    ``training.refit`` carries ``{train_n, inner_val_n, seed}``, the rule's descriptive keys (``rule``,
    ``epochs``, ``epochs_from``, ``median``, ``weights``, ``lr_scheduler``, ``early_stopping``,
    ``inner_val_role``; the guard thresholds are not copied), ``epochs_source``, and ``best_epoch`` and
    ``stopped_early`` completed by the seam.

    Guards, all before any training or file write, are those of :func:`run_cv_unit`: with
    ``ctx.test_policy == "locked"`` a test id in the refit sets raises Phase 5 ``TestAccessRefused``
    (D-03(c); the lock is only read, never acquired), and a device that needs the GPU lease without the
    caller's held ``ctx.lease`` raises ``GpuLeaseConfigError``. The lease is never acquired or released here.
    ``TrainingDivergedError`` propagates and nothing is saved.
    """
    problems = validate_refit_block(refit_rule, canonical=False)
    if problems:
        raise RefitRuleError("refit rule: " + "; ".join(problems))
    overrides = refit_training_overrides(refit_rule, refit_epochs)  # also refuses E < 1 and a non-integer E
    train, inner_val = tuple(split.refit.train), tuple(split.refit.inner_val)
    if not train or not inner_val:
        raise ValueError("The refit needs a non-empty train set and inner validation set.")
    _refuse_locked_ids(ctx, (*train, *inner_val))
    _require_caller_lease(ctx)
    refit_ctx = dataclasses.replace(ctx, training_config=dataclasses.replace(ctx.training_config, **overrides))
    epochs = int(refit_epochs)
    training_meta: dict[str, Any] = {
        "cv": dict(training_cv),
        "refit": {
            "train_n": len(train),
            "inner_val_n": len(inner_val),
            "seed": int(seed),
            "rule": refit_rule["rule"],
            "epochs": epochs,
            "epochs_from": refit_rule["epochs_from"],
            "median": refit_rule["median"],
            "weights": refit_rule["weights"],
            "lr_scheduler": refit_rule["lr_scheduler"],
            "early_stopping": refit_rule["early_stopping"],
            "inner_val_role": refit_rule["inner_val_role"],
            "epochs_source": copy.deepcopy(dict(epochs_source)),
        },
    }
    if ctx.cfg.get("ablation"):  # DR-06: V1-V5 refit contracts carry the D-16 ablation block, like run_cv_unit
        training_meta["ablation"] = copy.deepcopy(dict(ctx.cfg["ablation"]))
    output = run_training(
        refit_ctx,
        train_ids=train,
        val_ids=inner_val,
        eval_sets={"train": train, "inner_val": inner_val},
        out_dir=Path(out_dir),
        model_id=model_id,
        seed=seed,
        learning_rate=learning_rate,
        training_meta=training_meta,
        calibration=calibration,
        log=log,
    )
    if len(output.history) != epochs or output.stopped_early:
        raise RefitRuleError(
            f"The refit ran {len(output.history)} epoch(s) (stopped early: {output.stopped_early}); "
            f"the pre-registered rule is exactly {epochs}."
        )
    return output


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
