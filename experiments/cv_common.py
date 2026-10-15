"""Shared CLI helpers of the Phase 7 cross-validation CLIs (07-13; D-02, D-03, D-12, D-14, D-17).

Imported by ``run_cv.py`` today and by ``refit_model.py`` / ``analyze_cv.py`` (07-15, 07-18) and Phase 9's
``run_ablation.py`` later. Nothing here trains or evaluates anything; it loads and checks the pre-registered
inputs of a CV run, builds the :class:`~wsi_ai.training.runner.CVContext` and unit specs, and writes the
run manifest.

Exit codes (one table for every Phase 5-9 and 16 CLI, 07 D-05): 0 ok, 1 an item failed (a diverged unit),
2 usage / config / protocol / preflight, 3 integrity (sha or amendment mismatch, leakage, refusal to
overwrite), 4 test access refused or a test id leaked, 5 ``gpu_busy``, 6 missing or non-pinned features.
Messages and payloads carry counts, reason codes and set names, never slide ids or patient ids.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType
from typing import Any

import yaml
from wsi_ai.datasets.cohort_batch import COHORT_EXTRACTIONS_SCHEMA, is_real_cohort
from wsi_ai.evaluation.protocol import (
    ProtocolError,
    load_protocol,
)
from wsi_ai.evaluation.run_manifest import write_run_manifest
from wsi_ai.evaluation.test_lock import TestLock
from wsi_ai.features.encoder_specs import (
    UnknownEncoderError,
    encoder_availability,
    get_encoder_spec,
)
from wsi_ai.models.checkpoint import PROVENANCE_SYNTHETIC, PROVENANCE_TRAINED
from wsi_ai.models.factory import supported_architectures
from wsi_ai.runtime.gpu_session import GPU_BUSY_EXIT_CODE
from wsi_ai.runtime.paths import (
    PathConfigError,
    processed_dir,
    relative_to_repo,
    repo_root,
)
from wsi_ai.tasks.cv_freeze import FrozenSplitIntegrityError, extraction_pins
from wsi_ai.tasks.labels import LabelValidationError, LabeledDataset, load_labeled_dataset
from wsi_ai.tasks.splits import CrossValidationSplit, CVSplitError, load_cv_split
from wsi_ai.tasks.task_config import TaskConfigError, TaskConfig, load_task_config
from wsi_ai.training.bag_dataset import FeatureSelector
from wsi_ai.training.runner import (
    CVContext,
    CVUnitSpec,
    load_training_defaults,
    merge_training_config,
)
from wsi_ai.training.trainer import TrainingConfig, TrainingConfigError

EXIT_OK = 0
EXIT_ITEMS_FAILED = 1
EXIT_CONFIG = 2
EXIT_INTEGRITY = 3
EXIT_TEST_REFUSED = 4
EXIT_GPU_BUSY = GPU_BUSY_EXIT_CODE
EXIT_MISSING_FEATURES = 6

TEST_POLICIES = ("locked",)
PROVENANCES = (PROVENANCE_TRAINED, PROVENANCE_SYNTHETIC)
DEFAULT_LEASE_WAIT_S = 1800.0
DEFAULT_MIN_FREE_VRAM_GIB = 1.0
LEASE_MODES = {"auto": "auto", "true": "on", "on": "on", "false": "off", "off": "off"}
CV_MANIFEST_KIND = "cv_v0"

_ERROR_NAMES = {
    EXIT_ITEMS_FAILED: "items_failed",
    EXIT_CONFIG: "config",
    EXIT_INTEGRITY: "integrity",
    EXIT_TEST_REFUSED: "test_access_refused",
    EXIT_GPU_BUSY: "gpu_busy",
    EXIT_MISSING_FEATURES: "missing_features",
}
_REQUIRED_KEYS = (
    "run_kind", "variant", "architecture", "provenance", "test_policy", "task_config", "eval_protocol",
    "training_defaults", "shared_hparams", "cohort_extractions", "cv", "model_id_prefix", "features",
    "model", "training",
)
_QC_REQUIRED_COLUMNS = (
    "slide_id", "split", "site_id", "mpp_x", "mag_class", "scanner_id", "scan_year", "compression",
    "est_tissue_patches", "qc_status",
)


class CliError(Exception):
    """A tabled failure: one JSON object on stderr (``payload`` or a generated one) and ``code`` as the exit status."""

    def __init__(self, code: int, message: str, payload: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.payload = payload

    def stderr_payload(self) -> dict[str, Any]:
        if self.payload is not None:
            return self.payload
        return {"error": _ERROR_NAMES.get(self.code, "error"), "message": str(self), "exit_code": self.code}


# --------------------------------------------------------------------------- paths
def resolve_arg_path(value: str | Path) -> Path:
    """A command-line path: absolute as given, relative against :func:`repo_root` (never the CWD)."""
    path = Path(value)
    return path if path.is_absolute() else repo_root() / path


def resolve_ref(cfg_path: Path | str, value: str | Path) -> Path:
    """A file reference inside the config: relative to the config file (the ``train_mil.py`` convention)."""
    path = Path(value)
    return path if path.is_absolute() else (Path(cfg_path).resolve().parent / path).resolve()


def sha256_file(path: Path | str) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


# --------------------------------------------------------------------------- config
def encoder_entries(feat_cfg: Any) -> tuple[list[dict[str, Any]], tuple[str, ...]]:
    """``features.encoders`` (D-31) or the single ``encoder_id`` style -> ``(entries, roles)``; both styles -> exit 2."""
    if not isinstance(feat_cfg, dict):
        raise CliError(EXIT_CONFIG, "The 'features' config block must be a mapping.")
    has_list = "encoders" in feat_cfg
    has_legacy = "encoder_id" in feat_cfg or "encoder_weights_dir" in feat_cfg
    if has_list and has_legacy:
        raise CliError(
            EXIT_CONFIG, "Use either features.encoders or features.encoder_id/encoder_weights_dir, not both."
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


def load_cv_config(path: Path | str) -> dict[str, Any]:
    """Parse and validate the D-14 keys of a CV config; ``test_policy`` must be ``locked`` (exit 2 otherwise)."""
    target = Path(path)
    try:
        cfg = yaml.safe_load(target.read_bytes())
    except OSError:
        raise CliError(EXIT_CONFIG, "The CV config file cannot be read.") from None
    except yaml.YAMLError:
        raise CliError(EXIT_CONFIG, "The CV config file is not valid YAML.") from None
    if not isinstance(cfg, dict):
        raise CliError(EXIT_CONFIG, "The CV config must be a mapping.")
    missing = [k for k in _REQUIRED_KEYS if k not in cfg]
    if missing:
        raise CliError(EXIT_CONFIG, f"The CV config is missing {missing}.")
    if cfg["run_kind"] != "cv":
        raise CliError(EXIT_CONFIG, "run_kind must be 'cv'.")
    if cfg["test_policy"] not in TEST_POLICIES:
        raise CliError(EXIT_CONFIG, "test_policy must be 'locked' (07 D-03).")
    if cfg["provenance"] not in PROVENANCES:
        raise CliError(EXIT_CONFIG, f"provenance must be '{PROVENANCE_TRAINED}' or '{PROVENANCE_SYNTHETIC}'.")
    if cfg["architecture"] not in supported_architectures():
        raise CliError(
            EXIT_CONFIG, f"Unknown architecture '{cfg['architecture']}'; supported: {list(supported_architectures())}."
        )
    cv = cfg["cv"]
    if not isinstance(cv, dict) or not cv.get("split_file") or "split_sha256" not in cv:
        raise CliError(EXIT_CONFIG, "cv needs split_file and split_sha256 (null until the freeze is pinned).")
    for key in ("training", "model", "features"):
        if not isinstance(cfg[key], dict):
            raise CliError(EXIT_CONFIG, f"The '{key}' config block must be a mapping.")
    if "learning_rate" in cfg["training"]:
        raise CliError(EXIT_CONFIG, "training.learning_rate is taken only from the evaluation protocol (D-14).")
    missing_mode = cfg.get("missing_features", "error")
    if missing_mode not in ("error", "skip"):
        raise CliError(EXIT_CONFIG, "missing_features must be 'error' or 'skip'.")
    if missing_mode != "error" and cfg["provenance"] == PROVENANCE_TRAINED:
        raise CliError(EXIT_CONFIG, "missing_features: skip is refused for trained provenance (D-05).")
    encoder_entries(cfg["features"])
    lease = cfg.get("lease") or {}
    if not isinstance(lease, dict):
        raise CliError(EXIT_CONFIG, "The 'lease' config block must be a mapping.")
    return cfg


def lease_settings(args: argparse.Namespace, cfg: Mapping[str, Any]) -> tuple[str, float, str | None, float]:
    """Effective ``(mode, wait_s, ollama_host, min_free_vram_gib)``: explicit flag, else ``lease:`` block, else default."""
    block = cfg.get("lease") or {}
    unknown = sorted(set(block) - {"enabled", "wait_s", "ollama_host", "min_free_vram_gib"})
    if unknown:
        raise CliError(EXIT_CONFIG, f"Unknown lease keys {unknown}.")
    if args.gpu_lease is not None:
        mode = args.gpu_lease
    else:
        mode = LEASE_MODES.get(str(block.get("enabled", "auto")).lower())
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


def honesty_for(provenance: str, real: bool) -> str:
    """``TRAINED-ON-REAL`` only for trained provenance on a real cohort; everything else is ``SYNTHETIC-TESTED``."""
    return "TRAINED-ON-REAL" if provenance == PROVENANCE_TRAINED and real else "SYNTHETIC-TESTED"


# --------------------------------------------------------------------------- inputs
@dataclass
class CVInputs:
    """Everything a CV invocation reads: the loaded task, the verified frozen split and the pinned registry."""

    cfg: dict[str, Any]
    cfg_path: Path
    cfg_bytes: bytes
    config_sha256: str
    task: TaskConfig
    dataset: LabeledDataset
    real: bool
    provenance: str
    honesty_level: str
    split_path: Path
    split_sha256: str
    split_pinned: bool
    split: CrossValidationSplit
    split_mapping: dict[str, Any]
    registry_path: Path
    registry_sha256: str
    registry: dict[str, Any]
    pins: dict[str, str]  # extraction pins of the DEVELOPMENT slides only
    dev_ids: list[str]
    test_ids: list[str]
    test_patient_keys: list[str]
    protocol_path: Path
    protocol_sha256: str
    protocol_bytes: bytes
    defaults_path: Path
    shared_path: Path
    shared_sha256: str | None
    extras: dict[str, Any] = field(default_factory=dict)


def load_registry(path: Path) -> tuple[dict[str, Any], str]:
    """The ``cohort-extractions/1.0`` registry and its file sha, checked against its ``.sha256`` sidecar (exit 3)."""
    if not path.is_file():
        raise CliError(EXIT_CONFIG, "The cohort extraction registry does not exist; run prepare_features.py first.")
    sha = sha256_file(path)
    sidecar = path.with_name(path.name + ".sha256")
    if not sidecar.is_file():
        raise CliError(EXIT_INTEGRITY, "The extraction registry has no .sha256 sidecar.")
    fields = sidecar.read_text(encoding="utf-8").split()
    if not fields or fields[0] != sha:
        raise CliError(EXIT_INTEGRITY, "The extraction registry differs from its .sha256 sidecar.")
    try:
        registry = json.loads(path.read_bytes().decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise CliError(EXIT_INTEGRITY, "The extraction registry is not valid JSON.") from None
    if not isinstance(registry, dict) or registry.get("schema") != COHORT_EXTRACTIONS_SCHEMA:
        raise CliError(EXIT_INTEGRITY, f"The extraction registry is not a {COHORT_EXTRACTIONS_SCHEMA} file.")
    return registry, sha


def load_cv_inputs(cfg: dict[str, Any], cfg_path: Path | str) -> CVInputs:
    """Load and cross-check the task, the frozen split (pin, ``load_cv_split``), the registry and the file refs.

    The held-out slides are identified here (``split.test``) and never resolved: ``dev_ids`` and ``pins`` cover
    the development slides only (D-03(b)). A null split pin on a real cohort exits 2, a pin mismatch exits 3.
    """
    cfg_path = Path(cfg_path)
    cfg_bytes = cfg_path.read_bytes()
    try:
        task = load_task_config(resolve_ref(cfg_path, cfg["task_config"]))
        if task.dataset_manifest is None:
            raise CliError(EXIT_CONFIG, "The task config must set dataset_manifest.")
        dataset = load_labeled_dataset(task.dataset_manifest, task, data_dir=None, require_files=False)
    except (TaskConfigError, LabelValidationError) as exc:
        raise CliError(EXIT_CONFIG, str(exc)) from None
    except OSError:
        raise CliError(EXIT_CONFIG, "The task config or its label table cannot be read.") from None
    real = is_real_cohort(task)
    provenance = cfg["provenance"]
    if real and provenance != PROVENANCE_TRAINED:
        raise CliError(EXIT_CONFIG, "A real cohort needs provenance trained_on_labeled_data.")

    split_path = resolve_ref(cfg_path, cfg["cv"]["split_file"])
    if not split_path.is_file():
        raise CliError(EXIT_CONFIG, "The frozen CV split does not exist; run freeze_cv_split.py first.")
    split_sha = sha256_file(split_path)
    pin = cfg["cv"].get("split_sha256")
    if pin is None:
        if real:
            raise CliError(EXIT_CONFIG, "cv.split_sha256 is not pinned (07-02 pins it after the freeze).")
    elif not isinstance(pin, str) or pin != split_sha:
        raise CliError(EXIT_INTEGRITY, "The frozen split file differs from the cv.split_sha256 pin.")
    try:
        split = load_cv_split(split_path, dataset)
        split_mapping = json.loads(split_path.read_bytes().decode("utf-8"))
    except CVSplitError as exc:
        raise CliError(EXIT_INTEGRITY, str(exc)) from None
    except (UnicodeDecodeError, ValueError):
        raise CliError(EXIT_INTEGRITY, "The frozen split is not valid JSON.") from None

    registry_path = resolve_ref(cfg_path, cfg["cohort_extractions"])
    registry, registry_sha = load_registry(registry_path)
    try:
        all_pins = extraction_pins(registry)
    except FrozenSplitIntegrityError as exc:
        raise CliError(EXIT_INTEGRITY, str(exc)) from None
    extra = split_mapping.get("extra") if isinstance(split_mapping.get("extra"), dict) else {}
    if extra.get("cohort_extractions_sha256") != registry_sha:
        raise CliError(EXIT_INTEGRITY, "The extraction registry is not the one the split was frozen against.")
    if extra.get("extraction_ids") != all_pins:
        raise CliError(EXIT_INTEGRITY, "The extraction pins of the split and the registry differ.")

    test_set = set(split.test)
    by_id = dataset.by_slide_id()
    dev_ids = sorted(sid for sid in by_id if sid not in test_set)
    test_ids = sorted(test_set)
    unpinned = [sid for sid in dev_ids if sid not in all_pins]
    if unpinned:
        raise CliError(EXIT_INTEGRITY, f"{len(unpinned)} development slide(s) have no extraction pin.")
    test_keys = sorted({dataset.patient_key(by_id[sid]) for sid in test_ids})

    protocol_path = resolve_ref(cfg_path, cfg["eval_protocol"])
    defaults_path = resolve_ref(cfg_path, cfg["training_defaults"])
    shared_path = resolve_ref(cfg_path, cfg["shared_hparams"])
    try:
        protocol_bytes = protocol_path.read_bytes()
    except OSError:
        raise CliError(EXIT_CONFIG, "The evaluation protocol file cannot be read.") from None
    return CVInputs(
        cfg=cfg, cfg_path=cfg_path, cfg_bytes=cfg_bytes, config_sha256=hashlib.sha256(cfg_bytes).hexdigest(),
        task=task, dataset=dataset, real=real, provenance=provenance,
        honesty_level=honesty_for(provenance, real),
        split_path=split_path, split_sha256=split_sha, split_pinned=pin is not None,
        split=split, split_mapping=split_mapping,
        registry_path=registry_path, registry_sha256=registry_sha, registry=registry,
        pins={sid: all_pins[sid] for sid in dev_ids},
        dev_ids=dev_ids, test_ids=test_ids, test_patient_keys=test_keys,
        protocol_path=protocol_path, protocol_sha256=hashlib.sha256(protocol_bytes).hexdigest(),
        protocol_bytes=protocol_bytes, defaults_path=defaults_path, shared_path=shared_path,
        shared_sha256=sha256_file(shared_path) if shared_path.is_file() else None,
    )


def load_frozen_protocol(path: Path) -> dict[str, Any]:
    """The frozen protocol mapping; anything else exits 2 (the CLI never runs from a template)."""
    try:
        return load_protocol(path)
    except ProtocolError as exc:
        raise CliError(EXIT_CONFIG, "; ".join(exc.problems)) from None


def protocol_learning_rate(inputs: CVInputs) -> float:
    """The shared learning rate recorded by the pilot-G amendment (``shared_hparams.learning_rate``)."""
    protocol = load_frozen_protocol(inputs.protocol_path)
    shared = protocol.get("shared_hparams")
    lr = shared.get("learning_rate") if isinstance(shared, Mapping) else None
    if isinstance(lr, bool) or not isinstance(lr, (int, float)) or not lr > 0:
        raise CliError(EXIT_CONFIG, "shared_hparams.learning_rate is not set; run pilot G and record it first.")
    return float(lr)


# --------------------------------------------------------------------------- context
def _selector(entry: Mapping[str, Any], patch_signature: Any, base: Path, provenance: str) -> FeatureSelector:
    """One encoder's :class:`FeatureSelector`.

    Trained provenance pins the installed weights sha and the encoder's preprocessing fingerprint (an unknown
    encoder or unavailable weights is exit 2). Synthetic provenance matches on encoder id and patch signature
    only, because synthetic caches carry placeholder identities.
    """
    encoder_id = entry["encoder_id"]
    if provenance == PROVENANCE_SYNTHETIC:
        return FeatureSelector(encoder_id=encoder_id, patch_signature=patch_signature)
    try:
        spec = get_encoder_spec(encoder_id)
    except UnknownEncoderError:
        raise CliError(EXIT_CONFIG, f"Unknown encoder '{encoder_id}'.") from None
    weights_sha = None
    weights_dir = entry.get("encoder_weights_dir")
    if weights_dir is not None:
        weights_path = Path(weights_dir)
        weights_path = weights_path if weights_path.is_absolute() else (base / weights_path).resolve()
        avail = encoder_availability(spec, weights_path)
        if not avail["available"]:
            raise CliError(EXIT_CONFIG, f"Encoder weights unavailable: {avail['reason']}")
        weights_sha = avail["weights_sha256"]
    return FeatureSelector(
        encoder_id=encoder_id,
        encoder_weights_sha256=weights_sha,
        preprocessing_fingerprint=spec.preprocessing.fingerprint(),
        patch_signature=patch_signature,
    )


def build_selectors(inputs: CVInputs) -> tuple[tuple[FeatureSelector, ...], tuple[str, ...]]:
    """``(selectors, encoder_roles)`` of the config's ``features`` block."""
    cfg = inputs.cfg
    entries, roles = encoder_entries(cfg["features"])
    signature = cfg["features"].get("patch_extraction")
    base = inputs.cfg_path.resolve().parent
    return tuple(_selector(e, signature, base, inputs.provenance) for e in entries), roles


def training_settings(inputs: CVInputs, *, learning_rate: float) -> tuple[TrainingConfig, dict[str, Any]]:
    """``(TrainingConfig, model overrides)``: the paper defaults merged with the config and the protocol lr."""
    cfg = inputs.cfg
    try:
        defaults = load_training_defaults(inputs.defaults_path)
        training, model = merge_training_config(
            defaults, {"training": {**cfg["training"], "learning_rate": learning_rate}, "model": cfg["model"]}
        )
        return TrainingConfig(**training), dict(model)
    except OSError:
        raise CliError(EXIT_CONFIG, "Cannot read the training defaults file.") from None
    except (TrainingConfigError, TypeError, ValueError) as exc:
        raise CliError(EXIT_CONFIG, f"Invalid training config: {exc}") from None


def build_cv_context(inputs: CVInputs, cfg: Mapping[str, Any], *, learning_rate: float) -> CVContext:
    """The D-15 :class:`CVContext` of a CV invocation (lease and test policy included; ``lease`` is set by the caller)."""
    training_config, model = training_settings(inputs, learning_rate=learning_rate)
    selectors, roles = build_selectors(inputs)
    run_cfg = {
        "cv_provenance": {
            "cv_split_sha256": inputs.split_sha256,
            "test_set_sha256": inputs.split.test_set_sha256,
            "eval_protocol_sha256": inputs.protocol_sha256,
        },
        "config_sha256": inputs.config_sha256,
        "variant": cfg["variant"],
    }
    return CVContext(
        task=inputs.task,
        dataset=inputs.dataset,
        processed_dir=processed_dir(),
        selectors=selectors,
        training_config=training_config,
        architecture=cfg["architecture"],
        model_overrides=MappingProxyType(model),
        provenance=inputs.provenance,
        model_version=str(cfg.get("model_version", "1.0.0")),
        extraction_ids=MappingProxyType(dict(inputs.pins)),
        missing_features=cfg.get("missing_features", "error"),
        encoder_roles=roles,
        cfg=MappingProxyType(run_cfg),
        test_ids=frozenset(inputs.test_ids),
        test_policy="locked",
        lease=None,
    )


def parse_index_list(text: str | None, *, upper: int, name: str) -> list[int] | None:
    """``"0,2"`` / ``"0-4"`` / ``"0-1,4"`` (inclusive ranges) -> sorted unique indices below ``upper``; None = all."""
    if text is None:
        return None
    out: set[int] = set()
    try:
        for part in str(text).split(","):
            part = part.strip()
            if "-" in part:
                lo, hi = part.split("-", 1)
                out.update(range(int(lo), int(hi) + 1))
            else:
                out.add(int(part))
    except ValueError:
        raise CliError(EXIT_CONFIG, f"--{name} must be a comma list or inclusive range of integers.") from None
    if not out or min(out) < 0 or max(out) >= upper:
        raise CliError(EXIT_CONFIG, f"--{name} must select indices in [0, {upper - 1}].")
    return sorted(out)


def unit_specs(
    split: CrossValidationSplit,
    *,
    repeats: Sequence[int] | None,
    folds: Sequence[int] | None,
    lr: float,
    prefix: str,
    base_dir: Path,
    variant: str,
) -> list[CVUnitSpec]:
    """One :class:`CVUnitSpec` per selected ``CVFold`` in (repeat, fold) order.

    ``seed`` is the fold's ``unit_seed`` (``seed + 100 r + k``), ``model_id`` is ``<prefix>__r{r}f{k}`` and the
    unit directory is ``base_dir/fold_{k}_rep_{r}``.
    """
    wanted_repeats = None if repeats is None else set(repeats)
    wanted_folds = None if folds is None else set(folds)
    specs: list[CVUnitSpec] = []
    for fold in split.folds:
        if wanted_repeats is not None and fold.repeat not in wanted_repeats:
            continue
        if wanted_folds is not None and fold.fold not in wanted_folds:
            continue
        specs.append(
            CVUnitSpec(
                variant=variant,
                repeat=fold.repeat,
                fold=fold.fold,
                train_ids=tuple(fold.train),
                inner_val_ids=tuple(fold.inner_val),
                outer_val_ids=tuple(fold.val),
                seed=fold.unit_seed,
                learning_rate=float(lr),
                model_id=f"{prefix}__r{fold.repeat}f{fold.fold}",
                unit_dir=Path(base_dir) / f"fold_{fold.fold}_rep_{fold.repeat}",
            )
        )
    return specs


# --------------------------------------------------------------------------- held-out lock
def held_out_lock(inputs: CVInputs) -> TestLock:
    """The lock of the held-out set, keyed by ``test.slide_ids_sha256`` of the LOADED split (D-03(f), XR-01).

    Read-only use: this CLI never calls ``acquire``. The split-file sha is provenance and never part of the key.
    """
    try:
        return TestLock.from_cv_split_dict(inputs.split_mapping)
    except ValueError as exc:
        raise CliError(EXIT_INTEGRITY, f"The split's held-out block is not usable as a lock key: {exc}") from None


def lock_status(inputs: CVInputs) -> dict[str, Any]:
    """``{task_id, test_set_sha256, lock_file_rel, access_count}`` read from the Phase 5 test lock."""
    lock = held_out_lock(inputs)
    try:
        count = lock.access_count()
    except (OSError, ValueError):
        raise CliError(EXIT_INTEGRITY, "The held-out test lock file is unreadable.") from None
    return {
        "task_id": lock.task_id,
        "test_set_sha256": lock.test_set_sha256,
        "lock_file_rel": relative_to_repo(lock.path),
        "access_count": count,
    }


# --------------------------------------------------------------------------- manifest
def write_cv_manifest(
    run_dir: Path,
    *,
    run_id: str,
    inputs: CVInputs,
    lease: Mapping[str, Any] | None,
    lock: Mapping[str, Any],
    units_completed: Sequence[Mapping[str, Any]],
    units_failed: Sequence[Mapping[str, Any]],
    n_units_total: int,
    units_resumed: Sequence[Mapping[str, Any]] = (),
    reports: Sequence[Mapping[str, Any]] = (),
    learning_rate: float,
    status: str = "completed",
    kind: str = CV_MANIFEST_KIND,
) -> Path:
    """Write ``run_manifest.json`` once at the end of a CV run (Phase 5 core keys plus ``inputs``, ``test_lock``, ``units``).

    ``test_ids_absent`` is added afterwards by ``update_run_manifest`` once the run-dir scan has run. The core
    ``gpu_lease`` key cannot change after writing, which is why the manifest is not written earlier.
    """
    cfg = inputs.cfg
    models = [
        {
            "model_id": r["checkpoint"]["model_id"],
            "role": "cv_unit",
            "weights_sha256": r["checkpoint"]["weights_sha256"],
            "repeat": r["unit"]["repeat"],
            "fold": r["unit"]["fold"],
        }
        for r in reports
    ]
    encoders = list(reports[0].get("encoders") or []) if reports else []
    protocol_version = load_frozen_protocol(inputs.protocol_path).get("protocol_version")
    return write_run_manifest(
        run_dir,
        run_id=run_id,
        kind=kind,
        honesty_level=inputs.honesty_level,
        config_path=inputs.cfg_path,
        config_sha256=inputs.config_sha256,
        data={
            "task_id": inputs.task.task_id,
            "dataset_sha256": inputs.dataset.sha256,
            "label_csv_sha256": (inputs.task.extra.get("dataset") or {}).get("label_csv_sha256"),
            "cohort_id": (inputs.task.extra.get("dataset") or {}).get("cohort_id"),
            "source": "cohort",
        },
        split={
            "kind": "cv",
            "path": relative_to_repo(inputs.split_path),
            "sha256": inputs.split_sha256,
            "test_set_sha256": inputs.split.test_set_sha256,
        },
        models=models,
        encoders=encoders,
        seeds={"cv": inputs.split.config.seed, "unit_seed_rule": "seed+100*repeat+fold"},
        gpu_lease=dict(lease) if lease is not None else None,
        test_access={
            "status": "locked",
            "test_access_count": int(lock["access_count_after"]),
            "test_set_sha256": lock["test_set_sha256"],
        },
        status=status,
        extra={
            "inputs": {
                "cv_split": {"path": relative_to_repo(inputs.split_path), "sha256": inputs.split_sha256},
                "cohort_extractions": {
                    "path": relative_to_repo(inputs.registry_path), "sha256": inputs.registry_sha256,
                },
                "eval_protocol": {"sha256": inputs.protocol_sha256, "protocol_version": protocol_version},
                "training_defaults": {"sha256": sha256_file(inputs.defaults_path)},
                "shared_hparams": {"sha256": inputs.shared_sha256} if inputs.shared_sha256 else None,
            },
            "variant": cfg["variant"],
            "learning_rate": float(learning_rate),
            "test_lock": dict(lock),
            "units": {
                "total": int(n_units_total),
                "completed": [dict(u) for u in units_completed],
                "failed": [dict(u) for u in units_failed],
                "resumed": [dict(u) for u in units_resumed],
            },
        },
    )

