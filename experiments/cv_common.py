"""Shared CLI helpers of the Phase 7 cross-validation CLIs (07-13; D-02, D-03, D-12, D-14, D-17).

Imported by ``run_cv.py`` today and by ``refit_model.py`` / ``register_model.py`` / ``analyze_cv.py`` (07-15,
07-18) and Phase 9's ``run_ablation.py`` later. Nothing here trains or evaluates anything; it loads and checks
the pre-registered inputs of a CV run, builds the :class:`~wsi_ai.training.runner.CVContext` and unit specs, and writes the
run manifest.

Exit codes (one table for every Phase 5-9 and 16 CLI, 07 D-05): 0 ok, 1 an item failed (a diverged unit),
2 usage / config / protocol / preflight, 3 integrity (sha or amendment mismatch, leakage, refusal to
overwrite), 4 test access refused or a test id leaked (a CV run that recorded a held-out access is refused
as complete, 07-27 CR-01), 5 ``gpu_busy``, 6 missing or non-pinned features, 9 ``refit_uninformative`` (the
refit's chance-level guard refused the checkpoint; raised by ``refit_model.py``, 07-28).
Messages and payloads carry counts, reason codes and set names, never slide ids or patient ids.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType
from typing import Any

import yaml
from wsi_ai.datasets.cohort_batch import COHORT_EXTRACTIONS_SCHEMA, is_real_cohort
from wsi_ai.evaluation.protocol import (
    ProtocolError,
    check_protocol_chain,
    check_shared_hparams,
    check_training_defaults,
    load_protocol,
    protocol_refit_block,
)
from wsi_ai.evaluation.cv_analysis import scan_run_dir
from wsi_ai.evaluation.refit_rule import validate_refit_block
from wsi_ai.evaluation.run_manifest import (
    RunManifestError,
    load_run_manifest,
    update_run_manifest,
    write_run_manifest,
)
from wsi_ai.evaluation.test_lock import TestAccessRefused, TestLock
from wsi_ai.features.encoder_specs import (
    UnknownEncoderError,
    encoder_availability,
    get_encoder_spec,
)
from wsi_ai.models.checkpoint import CHECKPOINT_JSON, PROVENANCE_SYNTHETIC, PROVENANCE_TRAINED
from wsi_ai.models.factory import supported_architectures
from wsi_ai.runtime.gpu_lease import GpuBusyError, GpuLeaseConfigError
from wsi_ai.runtime.gpu_session import GPU_BUSY_EXIT_CODE, gpu_session
from wsi_ai.runtime.paths import (
    PathConfigError,
    RunDirError,
    assert_run_dir_allowed,
    processed_dir,
    relative_to_repo,
    repo_root,
    resolve_run_dir,
    splits_dir,
)
from wsi_ai.tasks.cv_freeze import FrozenSplitIntegrityError, extraction_pins
from wsi_ai.tasks.labels import (
    LabeledDataset,
    LabelValidationError,
    load_labeled_dataset,
)
from wsi_ai.tasks.splits import (
    PATIENT_SENSITIVITY_CV_5X3,
    SITE_CV_5X3,
    CrossValidationSplit,
    CVConfig,
    CVSplitError,
    load_cv_split,
)
from wsi_ai.tasks.task_config import TaskConfig, TaskConfigError, load_task_config
from wsi_ai.training.bag_dataset import FeatureSelector, resolve_bags
from wsi_ai.training.runner import (
    CV_UNIT_REPORT_SCHEMA,
    CVContext,
    CVUnitSpec,
    FeatureIdentityError,
    MissingFeaturesError,
    TrainingDivergedError,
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
EXIT_REFIT_UNINFORMATIVE = 9  # 07 D-05: the refit guard refused an uninformative checkpoint (refit_model.py, 07-28)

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
    EXIT_REFIT_UNINFORMATIVE: "refit_uninformative",
}
_REQUIRED_KEYS = (
    "run_kind", "variant", "architecture", "provenance", "test_policy", "task_config", "eval_protocol",
    "training_defaults", "shared_hparams", "cohort_extractions", "cv", "model_id_prefix", "features",
    "model", "training",
)
QC_REQUIRED_COLUMNS = (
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


def reasoned_error(code: int, reason: str, message: str) -> CliError:
    """A :class:`CliError` whose stderr payload carries an explicit D-45 ``reason`` code (never inferred from the text).

    Callers that map a failure to a reason code (``run_ablation._reason_for_prereg``) read ``payload["reason"]``
    first, so rewording ``message`` cannot change the reason.
    """
    return CliError(
        code, message, {"error": _ERROR_NAMES.get(code, "error"), "message": message, "exit_code": code, "reason": reason}
    )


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


_RECORDED_VAR = re.compile(r"^\$(WSI_[A-Z0-9_]+)(?:/(.*))?$")


def resolve_recorded_path(text: str) -> Path:
    """The file a run manifest recorded with ``relative_to_repo`` (07-15; D-02, D-27).

    ``"$WSI_<VAR>/rest"`` is the absolute directory in the environment variable ``WSI_<VAR>`` joined with
    ``rest`` (the variable must be set and absolute, else exit 2); anything else is relative to
    :func:`repo_root`. An absolute text or a ``..`` segment is refused (exit 2) because a recorded path never
    contains either. Nothing here touches the file system beyond reading the environment.
    """
    if not isinstance(text, str) or not text.strip():
        raise CliError(EXIT_CONFIG, "The run manifest lacks a recorded input path.")
    match = _RECORDED_VAR.fullmatch(text)
    if text.startswith("$") and match is None:
        raise CliError(EXIT_CONFIG, "A recorded input path uses an unknown variable form.")
    rest = (match.group(2) or "") if match is not None else text
    if Path(rest).is_absolute() or ".." in Path(rest).parts:
        raise CliError(EXIT_CONFIG, "A recorded input path is absolute or leaves its root.")
    if match is None:
        return repo_root() / rest
    var = match.group(1)
    base = os.environ.get(var)
    if not base or not Path(base).is_absolute():
        raise CliError(EXIT_CONFIG, f"The recorded input path needs {var} set to an absolute directory.")
    return Path(base) / rest if rest else Path(base)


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


def load_cv_inputs(cfg: dict[str, Any], cfg_path: Path | str, *, cfg_bytes: bytes | None = None) -> CVInputs:
    """Load and cross-check the task, the frozen split (pin, ``load_cv_split``), the registry and the file refs.

    ``cfg_bytes`` (07-15) replaces the bytes read from ``cfg_path``: ``analyze_cv.py`` passes the run
    directory's byte copy of the config and the recorded original path, so file references still resolve
    relative to where the config lived while the sha is that of the copy.

    The held-out slides are identified here (``split.test``) and never resolved: ``dev_ids`` and ``pins`` cover
    the development slides only (D-03(b)). A null split pin on a real cohort exits 2, a pin mismatch exits 3.
    """
    cfg_path = Path(cfg_path)
    if cfg_bytes is None:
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


def read_lock(inputs: CVInputs) -> dict[str, Any]:
    """``{task_id, test_set_sha256, lock_file_rel, access_count}`` read from the Phase 5 test lock (no checks)."""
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


def check_no_legacy_lock(inputs: CVInputs) -> None:
    """A lock file named after the split-FILE sha is a legacy key (D-03(f)): exit 3."""
    legacy = held_out_lock(inputs).path.with_name(f"{inputs.split_sha256}.json")
    if legacy.exists():
        raise CliError(
            EXIT_INTEGRITY, "A held-out lock keyed by the split-file sha exists; the lock key is test_set_sha256.",
            {"error": "legacy_lock_key", "message": "legacy lock keyed by the split-file sha"},
        )


def lock_status(inputs: CVInputs, *, require_unaccessed: bool = True) -> dict[str, Any]:
    """:func:`read_lock` after the legacy-key check; a non-zero count exits 4 unless ``require_unaccessed`` is false."""
    check_no_legacy_lock(inputs)
    status = read_lock(inputs)
    if require_unaccessed and status["access_count"] != 0:
        message = f"The held-out test set has been accessed {status['access_count']} time(s); CV runs need 0."
        raise CliError(
            EXIT_TEST_REFUSED, message,
            {"error": "test_access_refused", "reason_code": "test_set_already_accessed", "message": message},
        )
    return status


# --------------------------------------------------------------------------- pre-registration (D-12)
def git_tracked_and_clean(path: Path | str) -> bool:
    """True iff ``path`` is tracked by git and has no uncommitted change (fixed argv, no shell, cwd = repo root)."""
    root = repo_root().resolve()
    try:
        rel = Path(path).resolve().relative_to(root).as_posix()
    except ValueError:
        return False
    try:
        tracked = subprocess.run(
            ["git", "ls-files", "--error-unmatch", "--", rel],
            cwd=str(root), capture_output=True, text=True, timeout=30, check=False,
        )
        if tracked.returncode != 0:
            return False
        status = subprocess.run(
            ["git", "status", "--porcelain", "--", rel],
            cwd=str(root), capture_output=True, text=True, timeout=30, check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return status.returncode == 0 and not status.stdout.strip()


def verify_training_defaults(protocol: Mapping[str, Any], defaults_path: Path) -> None:
    """The training defaults file must still match the protocol's ``training_defaults_sha256`` (mismatch exits 3)."""
    problems = check_training_defaults(protocol, defaults_path)
    if problems:
        mismatch = any("does not match" in p for p in problems)
        raise CliError(EXIT_INTEGRITY if mismatch else EXIT_CONFIG, "; ".join(problems))


SPLIT_ROLES = ("primary", "sensitivity")
SENSITIVITY_PURPOSE = "sensitivity"  # the ``extra.purpose`` ``freeze_cv_split.py --purpose sensitivity`` writes (09-13)


def verify_cv_mapping(
    protocol: Mapping[str, Any],
    *,
    real: bool,
    split_config: CVConfig | None = None,
    split_role: str = "primary",
) -> CVConfig:
    """The protocol ``cv`` block must map onto a ``CVConfig`` (real cohorts: onto ``SITE_CV_5X3`` and the patient
    sensitivity overlay onto ``PATIENT_SENSITIVITY_CV_5X3``) and equal the frozen split's config (exit 3).

    ``split_role`` ``"primary"`` (default, unchanged) compares the split config with the site-grouped mapping;
    ``"sensitivity"`` compares it with the ``cv.sensitivity`` overlay (``from_protocol_cv(..., sensitivity=True)``,
    real cohorts: ``PATIENT_SENSITIVITY_CV_5X3``) and returns that configuration (DR-04, D-43).
    """
    if split_role not in SPLIT_ROLES:
        raise CliError(EXIT_CONFIG, f"cv.role must be one of {list(SPLIT_ROLES)}.")
    try:
        config = CVConfig.from_protocol_cv(protocol["cv"])
        sensitivity = CVConfig.from_protocol_cv(protocol["cv"], sensitivity=True)
    except (CVSplitError, KeyError, TypeError, ValueError):
        raise CliError(EXIT_CONFIG, "The protocol cv block does not map onto a CVConfig.") from None
    if real and (config != SITE_CV_5X3 or sensitivity != PATIENT_SENSITIVITY_CV_5X3):
        raise CliError(EXIT_CONFIG, "The protocol cv block drifted from SITE_CV_5X3 for a real cohort.")
    if split_role == "sensitivity":
        if split_config is not None and sensitivity != split_config:
            raise CliError(
                EXIT_INTEGRITY, "The protocol cv.sensitivity overlay differs from the config of the frozen split."
            )
        return sensitivity
    if split_config is not None and config != split_config:
        raise CliError(EXIT_INTEGRITY, "The protocol cv block differs from the config of the frozen split.")
    return config


@dataclass(frozen=True)
class ChainCopies:
    """The byte copies that prove the amendment chain: the pilot run's v1 and, for v3, the CV run's v2."""

    record: dict[str, Any]  # amendments[0], the pilot-G record
    v1: Mapping[str, Any]
    v2: Mapping[str, Any] | None  # the CV run's copy, only for a v3 protocol


def _read_copy(run_ref: Any, *, what: str, expected_sha: Any) -> Mapping[str, Any]:
    """A run directory's ``eval_protocol.yaml`` copy: unavailable exits 2, a sha or content problem exits 3."""
    try:
        run_dir = resolve_run_dir(str(run_ref))
        raw = (run_dir / "eval_protocol.yaml").read_bytes()
    except (PathConfigError, OSError):
        raise CliError(EXIT_CONFIG, f"The {what} of the amendment is not available (eval_protocol.yaml copy).") from None
    if hashlib.sha256(raw).hexdigest() != expected_sha:
        raise CliError(EXIT_INTEGRITY, f"The {what}'s protocol copy does not match the amendment's from_sha256.")
    try:
        loaded = yaml.safe_load(raw)
    except yaml.YAMLError:
        raise CliError(EXIT_INTEGRITY, f"The {what}'s protocol copy is not valid YAML.") from None
    if not isinstance(loaded, Mapping):
        raise CliError(EXIT_INTEGRITY, f"The {what}'s protocol copy is not a mapping.")
    return loaded


def load_chain_copies(protocol: Mapping[str, Any]) -> ChainCopies:
    """Resolve and byte-check the run copies the amendment chain of ``protocol`` stands on (D-12, R-25).

    Version 2: the pilot run's copy of v1 (``amendments[0].pilot_run_id``, sha == ``from_sha256``). Version 3:
    additionally the CV run's copy of v2 (``amendments[1].cv_run_id``, sha == ``amendments[1].from_sha256``).
    A run directory or copy that is not available exits 2; a sha or YAML problem exits 3. Both run ids go
    through :func:`resolve_run_dir`, so each must be a direct child of the experiments runs dir.
    """
    version = protocol.get("protocol_version")
    amendments = protocol.get("amendments")
    record = amendments[0] if isinstance(amendments, list) and amendments else None
    if not isinstance(record, Mapping):
        raise CliError(EXIT_CONFIG, "The protocol carries no amendment record.")
    if version not in (2, 3) or isinstance(version, bool):
        raise CliError(EXIT_CONFIG, "Only an amended protocol v2 or v3 has an amendment chain to verify.")
    v1 = _read_copy(record.get("pilot_run_id"), what="pilot run", expected_sha=record.get("from_sha256"))
    v2 = None
    if version == 3:
        refit_record = amendments[1] if len(amendments) > 1 else None
        if not isinstance(refit_record, Mapping):
            raise CliError(EXIT_CONFIG, "The protocol v3 carries no refit-rule amendment record.")
        v2 = _read_copy(
            refit_record.get("cv_run_id"), what="CV run", expected_sha=refit_record.get("from_sha256")
        )
    return ChainCopies(record=dict(record), v1=v1, v2=v2)


SPLIT_REDERIVATIONS_FILE = "split_rederivations.json"
SPLIT_REDERIVATION_SCHEMA = "split-rederivation/1.0"


def _cv_split_bytes(payload: Mapping[str, Any]) -> bytes:
    """The ``cv-split/1.0`` serialiser (``wsi_ai.tasks.splits.cv_split_canonical_bytes``) over a parsed document."""
    return (json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=True, allow_nan=False) + "\n").encode("ascii")


def rederived_original_split_sha(task_id: object, split_sha256: str) -> str | None:
    """The pinned split sha a re-derived split stands in for, proven by recomputation; None without a record.

    A split re-frozen after the cohort was re-acquired (2026-10-26) has the same slides, folds and held-out set,
    but new extraction ids (``slide_version`` holds the file's mtime and inode), hence a new file sha.
    ``<splits_dir>/<task_id>/split_rederivations.json`` (git-ignored, next to the splits) names, per re-derived
    split file, the original extraction ids, the original registry sha and, for a sensitivity split, the original
    primary sha. The record is accepted only if the re-derived file still has its recorded sha AND putting
    exactly those provenance values back reproduces ``original_split_sha256`` byte for byte, so it can never
    stand in for a split whose membership differs. A record that fails the proof is exit 3, never a fallback.
    """
    if not isinstance(task_id, str) or not task_id:
        return None
    path = splits_dir() / task_id / SPLIT_REDERIVATIONS_FILE
    if not path.is_file():
        return None
    try:
        doc = json.loads(path.read_bytes().decode("utf-8"))
    except (OSError, ValueError):
        raise CliError(EXIT_INTEGRITY, f"{SPLIT_REDERIVATIONS_FILE} is not valid JSON.") from None
    if not isinstance(doc, dict) or doc.get("schema") != SPLIT_REDERIVATION_SCHEMA:
        raise CliError(EXIT_INTEGRITY, f"{SPLIT_REDERIVATIONS_FILE} is not a {SPLIT_REDERIVATION_SCHEMA} document.")
    for rec in doc.get("records") or []:
        if not isinstance(rec, dict) or rec.get("rederived_split_sha256") != split_sha256:
            continue
        name = rec.get("rederived_split_file")
        if not isinstance(name, str) or Path(name).name != name:
            raise CliError(EXIT_INTEGRITY, "split re-derivation: rederived_split_file must be a bare file name.")
        split_path = path.parent / name
        if not split_path.is_file() or sha256_file(split_path) != split_sha256:
            raise CliError(EXIT_INTEGRITY, "split re-derivation: the re-derived split file does not have its recorded sha.")
        payload = json.loads(split_path.read_bytes().decode("utf-8"))
        extra = payload.get("extra") if isinstance(payload.get("extra"), dict) else None
        original_ids = rec.get("original_extraction_ids")
        if (
            extra is None
            or not isinstance(original_ids, dict)
            or not isinstance(extra.get("extraction_ids"), dict)
            or set(extra["extraction_ids"]) != set(original_ids)
            or extra.get("cohort_extractions_sha256") != rec.get("rederived_cohort_extractions_sha256")
        ):
            raise CliError(EXIT_INTEGRITY, "split re-derivation: the record does not describe this split file.")
        extra["extraction_ids"] = dict(original_ids)
        extra["cohort_extractions_sha256"] = rec.get("original_cohort_extractions_sha256")
        primary = rec.get("primary_split_sha256")
        if primary is not None:
            if not isinstance(primary, dict) or extra.get("primary_split_sha256") != primary.get("rederived"):
                raise CliError(EXIT_INTEGRITY, "split re-derivation: the sensitivity split names another primary split.")
            extra["primary_split_sha256"] = primary.get("original")
        original = rec.get("original_split_sha256")
        if hashlib.sha256(_cv_split_bytes(payload)).hexdigest() != original:
            raise CliError(EXIT_INTEGRITY, "split re-derivation: restoring the recorded provenance does not reproduce the original split.")
        return original
    return None


def verify_amendment(
    protocol: Mapping[str, Any], *, split_sha256: str | None = None, test_set_sha256: str | None = None
) -> dict[str, Any]:
    """Check the amendment chain of ``protocol`` against the run byte copies (exit 2/3); returns the pilot-G record.

    v2: ``check_amendment`` against the pilot run's copy of v1. v3 (07-27): additionally the CV run's byte copy
    of v2 named by ``amendments[1].cv_run_id`` (sha == ``amendments[1].from_sha256``) and the whole chain
    through :func:`check_protocol_chain`. ``split_sha256`` / ``test_set_sha256`` (when given) must equal the
    values the pilot-G amendment recorded; a split re-derived after the re-acquisition passes only through the
    recomputed proof of :func:`rederived_original_split_sha`.
    """
    copies = load_chain_copies(protocol)
    problems = check_protocol_chain(protocol, v1=copies.v1, v2=copies.v2)
    if problems:
        raise CliError(EXIT_INTEGRITY, "amendment check failed: " + "; ".join(problems))
    record = copies.record
    if (
        split_sha256 is not None
        and record.get("cv_split_sha256") != split_sha256
        and rederived_original_split_sha(protocol.get("task_id"), split_sha256) != record.get("cv_split_sha256")
    ):
        raise CliError(EXIT_INTEGRITY, "The amendment was recorded for another frozen split file.")
    if test_set_sha256 is not None and record.get("test_set_sha256") != test_set_sha256:
        raise CliError(EXIT_INTEGRITY, "The amendment was recorded for another held-out set.")
    return dict(record)


def verify_refit_block(protocol: Mapping[str, Any], *, real: bool) -> dict[str, Any] | None:
    """The v3 ``cv.refit`` block (None for v1/v2); a real cohort needs exactly the canonical block (exit 3).

    A synthetic cohort accepts any structurally valid block (null guard thresholds disable a check), which is
    the escape the synthetic fixtures use.
    """
    block = protocol_refit_block(protocol)
    if protocol.get("protocol_version") == 3 or block is not None:
        problems = validate_refit_block(block, canonical=real)
        if problems:
            raise CliError(EXIT_INTEGRITY, "The protocol cv.refit block is not valid: " + "; ".join(problems))
    return block


def recipe_problems(inputs: CVInputs) -> list[str]:
    """Training / model keys of the config that differ from ``train_paper_defaults.yaml`` (device excluded)."""
    try:
        defaults = load_training_defaults(inputs.defaults_path)
    except (OSError, TrainingConfigError):
        return ["training defaults file is not readable"]
    problems: list[str] = []
    want = dict(defaults.get("training") or {})
    have = {**want, **{k: v for k, v in inputs.cfg["training"].items() if k != "device"}}
    problems += [f"training.{k}" for k in sorted(set(have) | set(want)) if have.get(k) != want.get(k)]
    want_model = dict(defaults.get("model") or {})
    have_model = {**want_model, **inputs.cfg["model"]}
    problems += [f"model.{k}" for k in sorted(set(have_model) | set(want_model)) if have_model.get(k) != want_model.get(k)]
    return problems


def check_preregistration(mode: str, inputs: CVInputs, cfg: Mapping[str, Any], cfg_path: Path | str) -> dict[str, Any]:
    """The D-12 guards of a run: raise :class:`CliError` 2 (state or usage) or 3 (sha or amendment mismatch).

    ``pilot_g``: unamended v1 with ``shared_hparams.learning_rate`` null, the split pin set, the split frozen
    under exactly this protocol file, matching training-defaults sha.
    ``cv`` / ``refit``: protocol v2 or v3 with a passing amendment check against the pilot run's copy (and the
    split and held-out shas the amendment recorded) and, for v3, the CV run's copy of v2 and the whole chain
    v1 -> v2 -> v3; matching training-defaults sha, a shared-hparams file consistent with the protocol. A real
    cohort's v3 ``cv.refit`` must equal the canonical block (exit 3). The refusal of a v2 refit is
    ``refit_model.py``'s (07-28): this check returns ``refit_rule`` (the v3 block, ``None`` under v2) for it.
    Real cohorts additionally need the paper recipe unchanged and the protocol, the config (and, for cv/refit,
    the shared-hparams file) tracked by git and clean; synthetic runs skip only the git checks and the recipe check.

    Split role (09-15, DR-04, D-39): ``cfg["cv"]["role"]`` is ``primary`` (default) or ``sensitivity``. A split
    frozen with ``extra.purpose == "sensitivity"`` can never stand in for the primary (exit 3). Role
    ``sensitivity`` is a ``cv`` mode only (``refit`` / ``pilot_g`` exit 2), needs ``cv.primary_split_sha256`` and a
    split whose own ``extra`` names that primary sha and the CURRENT protocol file sha (exit 3); the amendment chain
    is then verified against the PRIMARY split sha and the shared held-out set, and ``cv.sensitivity`` is the
    mapping compared with the split config. Every other check is unchanged.

    Returns the facts a preflight prints.
    """
    if mode not in ("pilot_g", "cv", "refit"):
        raise ValueError("mode must be pilot_g, cv or refit")
    protocol = load_frozen_protocol(inputs.protocol_path)
    version = protocol["protocol_version"]
    if protocol.get("task_id") != inputs.task.task_id:
        raise CliError(EXIT_INTEGRITY, "The protocol was frozen for another task.")
    shared = protocol.get("shared_hparams") if isinstance(protocol.get("shared_hparams"), Mapping) else {}
    extra = inputs.split_mapping.get("extra") if isinstance(inputs.split_mapping.get("extra"), dict) else {}
    cv_block = cfg.get("cv") if isinstance(cfg.get("cv"), Mapping) else {}
    role = cv_block.get("role", "primary")
    if role not in SPLIT_ROLES:
        raise CliError(EXIT_CONFIG, f"cv.role must be one of {list(SPLIT_ROLES)}.")
    primary_split_sha: str | None = None
    if role == "primary":
        if extra.get("purpose") == SENSITIVITY_PURPOSE:
            raise reasoned_error(
                EXIT_INTEGRITY, "split_config_mismatch",
                "The frozen split is a sensitivity split; it cannot be used under cv.role primary.",
            )
    else:
        if mode != "cv":
            raise CliError(EXIT_CONFIG, f"cv.role sensitivity is refused for a {mode} run; it is a cv-mode role only.")
        primary_split_sha = cv_block.get("primary_split_sha256")
        if not isinstance(primary_split_sha, str) or not primary_split_sha:
            raise CliError(EXIT_CONFIG, "cv.role sensitivity needs cv.primary_split_sha256 in the config.")
        if extra.get("purpose") != SENSITIVITY_PURPOSE:
            raise reasoned_error(
                EXIT_INTEGRITY, "split_config_mismatch", "cv.role sensitivity needs a split frozen with purpose sensitivity."
            )
        if extra.get("primary_split_sha256") != primary_split_sha:
            raise reasoned_error(
                EXIT_INTEGRITY, "split_sha_mismatch",
                "The sensitivity split was frozen from another primary split than cv.primary_split_sha256.",
            )
        if extra.get("eval_protocol_sha256") != inputs.protocol_sha256:
            raise reasoned_error(
                EXIT_INTEGRITY, "protocol_sha_mismatch", "The sensitivity split was not built under this protocol file."
            )
    refit_rule: dict[str, Any] | None = None
    if mode == "pilot_g":
        if version != 1 or protocol["amendments"]:
            raise CliError(EXIT_CONFIG, "Pilot G needs the unamended protocol v1.")
        if shared.get("learning_rate") is not None:
            raise CliError(EXIT_CONFIG, "Pilot G needs shared_hparams.learning_rate to be null in v1.")
        if not inputs.split_pinned:
            raise CliError(EXIT_CONFIG, "Pilot G needs cv.split_sha256 pinned in the config.")
        verify_training_defaults(protocol, inputs.defaults_path)
        if extra.get("eval_protocol_sha256") != inputs.protocol_sha256:
            raise CliError(EXIT_INTEGRITY, "The frozen split was not built under this protocol file.")
    else:
        if version not in (2, 3) or not protocol["amendments"]:
            raise CliError(
                EXIT_CONFIG,
                f"A {mode} run needs the amended protocol v2 or v3 (found version {version}); run pilot G first.",
            )
        record = verify_amendment(
            protocol,
            split_sha256=inputs.split_sha256 if role == "primary" else primary_split_sha,
            test_set_sha256=inputs.split.test_set_sha256,
        )
        if role == "primary" and extra.get("eval_protocol_sha256") != record.get("from_sha256"):
            raise CliError(EXIT_INTEGRITY, "The frozen split was not built under the protocol the amendment started from.")
        verify_training_defaults(protocol, inputs.defaults_path)
        if not inputs.shared_path.is_file():
            raise CliError(EXIT_CONFIG, "The shared-hparams file does not exist.")
        problems = check_shared_hparams(protocol, inputs.shared_path, protocol_sha256=inputs.protocol_sha256)
        if problems:
            raise CliError(EXIT_INTEGRITY, "shared hparams: " + "; ".join(problems))
        refit_rule = verify_refit_block(protocol, real=inputs.real)
    verify_cv_mapping(protocol, real=inputs.real, split_config=inputs.split.config, split_role=role)
    if inputs.real:
        diverged = recipe_problems(inputs)
        if diverged:
            raise CliError(EXIT_CONFIG, f"The config differs from train_paper_defaults.yaml: {diverged}.")
        files = [("protocol", inputs.protocol_path), ("config", Path(cfg_path))]
        if mode != "pilot_g":
            files.append(("shared hparams", inputs.shared_path))
        dirty = [name for name, path in files if not git_tracked_and_clean(path)]
        if dirty:
            raise CliError(EXIT_CONFIG, f"Not tracked by git or modified since the last commit: {dirty}.")
    return {
        "mode": mode,
        "protocol_version": version,
        "protocol_sha256": inputs.protocol_sha256,
        "training_defaults_sha256": protocol.get("training_defaults_sha256"),
        "learning_rate": shared.get("learning_rate"),
        "refit_rule": refit_rule,
    }


# --------------------------------------------------------------------------- PASS / FAIL reports
class Report:
    """PASS / FAIL lines of ``--preflight`` and ``--check-protocol`` (D-02) and the exit code they imply."""

    def __init__(self) -> None:
        self.lines: list[str] = []
        self.codes: list[int] = []

    def ok(self, name: str, detail: str = "") -> None:
        self.lines.append(f"PASS {name}" + (f": {detail}" if detail else ""))

    def fail(self, name: str, detail: str, code: int = EXIT_CONFIG) -> None:
        self.lines.append(f"FAIL {name}: {detail}")
        self.codes.append(code)

    def run(self, name: str, fn: Any) -> Any:
        """Run ``fn``; PASS with its returned detail text, or FAIL with the :class:`CliError` message."""
        try:
            result = fn()
        except CliError as exc:
            self.fail(name, str(exc), exc.code)
            return None
        self.ok(name, result if isinstance(result, str) else "")
        return result if result is not None else True

    @property
    def exit_code(self) -> int:
        if not self.codes:
            return EXIT_OK
        for code in (EXIT_INTEGRITY, EXIT_TEST_REFUSED):
            if code in self.codes:
                return code
        return EXIT_CONFIG

    def text(self) -> str:
        return "\n".join(self.lines)


def check_protocol(cfg: Mapping[str, Any], cfg_path: Path | str) -> Report:
    """``--check-protocol``: validate the frozen protocol, its training-defaults pin, the ``cv`` mapping and,
    for v2 and v3, the amendment chain, the v3 refit rule and the shared-hparams file. Needs neither the label
    table nor the split bytes."""
    report = Report()
    cfg_path = Path(cfg_path)
    protocol_path = resolve_ref(cfg_path, cfg["eval_protocol"])
    defaults_path = resolve_ref(cfg_path, cfg["training_defaults"])
    shared_path = resolve_ref(cfg_path, cfg["shared_hparams"])
    protocol = report.run("protocol", lambda: load_frozen_protocol(protocol_path))
    if protocol is None:
        return report
    protocol_sha = sha256_file(protocol_path)
    version = protocol["protocol_version"]
    report.ok("protocol_sha256", protocol_sha)
    report.run("training_defaults", lambda: (
        verify_training_defaults(protocol, defaults_path)
        or f"sha256 matches training_defaults_sha256 ({protocol.get('training_defaults_sha256')})"
    ))

    def cv_mapping() -> str:
        try:
            real = is_real_cohort(load_task_config(resolve_ref(cfg_path, cfg["task_config"])))
        except (TaskConfigError, OSError):
            raise CliError(EXIT_CONFIG, "The task config cannot be read to decide the cohort kind.") from None
        split_config = None
        split_path = resolve_ref(cfg_path, cfg["cv"]["split_file"])
        if split_path.is_file():
            try:
                split_config = CVConfig.from_dict(json.loads(split_path.read_bytes().decode("utf-8"))["config"])
            except (CVSplitError, KeyError, TypeError, ValueError):
                split_config = None
        config = verify_cv_mapping(protocol, real=real, split_config=split_config)
        return (
            f"from_protocol_cv: {config.n_folds} folds x {config.n_repeats} repeats, grouping {config.grouping}"
            + ("; equals SITE_CV_5X3" if real else "; reduced shape allowed (synthetic)")
            + ("; equals the frozen split config" if split_config is not None else "")
        )

    report.run("cv_config", cv_mapping)
    if version == 1:
        report.ok("amendment", "protocol v1: the pilot-G amendment is still pending")
        return report

    def amendment() -> str:
        split_path = resolve_ref(cfg_path, cfg["cv"]["split_file"])
        split_sha = test_sha = None
        if split_path.is_file():
            split_sha = sha256_file(split_path)
            try:
                test_sha = json.loads(split_path.read_bytes().decode("utf-8"))["test"]["slide_ids_sha256"]
            except (KeyError, TypeError, ValueError):
                test_sha = None
        verify_amendment(protocol, split_sha256=split_sha, test_set_sha256=test_sha)
        if version == 3:
            return "protocol v3: chain v1 -> v2 -> v3 verified (pilot run copy, CV run copy)"
        return f"protocol v{version}: only shared_hparams changed against the pilot run's copy"

    def refit_rule() -> str:
        try:
            real = is_real_cohort(load_task_config(resolve_ref(cfg_path, cfg["task_config"])))
        except (TaskConfigError, OSError):
            raise CliError(EXIT_CONFIG, "The task config cannot be read to decide the cohort kind.") from None
        block = verify_refit_block(protocol, real=real)
        guard = block["guard"]
        thresholds = ", ".join(f"{key} {guard[key]}" for key in sorted(guard))
        return (
            f"rule {block['rule']}; E = {block['median']} median of the CV-unit best epochs ({block['epochs_from']}); "
            f"weights {block['weights']}; lr_scheduler {block['lr_scheduler']}; early_stopping {block['early_stopping']}; "
            f"guard {thresholds}" + ("; equals the canonical block" if real else "; synthetic block allowed")
        )

    def shared() -> str:
        if not shared_path.is_file():
            raise CliError(EXIT_CONFIG, "The shared-hparams file does not exist.")
        problems = check_shared_hparams(protocol, shared_path, protocol_sha256=protocol_sha)
        if problems:
            raise CliError(EXIT_INTEGRITY, "; ".join(problems))
        return "consistent with the protocol"

    report.run("amendment", amendment)
    if version == 3:
        report.run("refit_rule", refit_rule)
    report.run("shared_hparams", shared)
    return report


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
    learning_rate: float | None,
    status: str = "completed",
    kind: str = CV_MANIFEST_KIND,
    extra: Mapping[str, Any] | None = None,
) -> Path:
    """Write ``run_manifest.json`` once at the end of a CV run (Phase 5 core keys plus ``inputs``, ``test_lock``, ``units``).

    ``test_ids_absent`` is added afterwards by ``update_run_manifest`` once the run-dir scan has run. The core
    ``gpu_lease`` key cannot change after writing, which is why the manifest is not written earlier.
    ``learning_rate`` is ``None`` for a pilot-G run whose rule found no learning rate (07-17); ``extra`` adds
    kind-specific keys (it may not collide with the keys written here or with the Phase 5 core keys).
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
            "learning_rate": None if learning_rate is None else float(learning_rate),
            "test_lock": dict(lock),
            "units": {
                "total": int(n_units_total),
                "completed": [dict(u) for u in units_completed],
                "failed": [dict(u) for u in units_failed],
                "resumed": [dict(u) for u in units_resumed],
            },
            **dict(extra or {}),
        },
    )


# --------------------------------------------------------------------------- completed CV run (07-18)
def resolve_run_ref(ref: str | Path, *, must_exist: bool = True) -> Path:
    """A run id or a direct child path via :func:`resolve_run_dir`; a deeper path (Phase 9 ``refit/<V>``) via
    :func:`assert_run_dir_allowed`. Anything outside the experiments runs dir raises ``RunDirError`` (exit 2)."""
    if isinstance(ref, str) and "/" not in ref and "\\" not in ref:
        return resolve_run_dir(ref, must_exist=must_exist)
    path = assert_run_dir_allowed(Path(ref))
    if must_exist and not path.is_dir():
        raise RunDirError("The run directory does not exist.")
    return path


def read_json_file(path: Path, what: str) -> dict[str, Any]:
    """A JSON object from ``path``; a missing, unreadable or non-object file exits 2 naming ``what`` only."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise CliError(EXIT_CONFIG, f"{what} is missing or not valid JSON.") from None
    if not isinstance(data, dict):
        raise CliError(EXIT_CONFIG, f"{what} must be a JSON object.")
    return data


@dataclass
class CompletedCVRun:
    """A finished ``cv_v0`` run directory and the analysis files a refit and a registration read (07-18)."""

    run_dir: Path
    manifest: dict[str, Any]
    summary: dict[str, Any]
    temperature: dict[str, Any]
    bias: dict[str, Any] | None  # {site_probe, scanner_probe, confounder_baselines, flags}; None when a file is missing
    # (a run analysed with --skip-probes, recorded as analysis.probes == "skipped", has null probe entries instead)
    protocol: dict[str, Any] | None  # the run's byte copy of the evaluation protocol, parsed
    protocol_sha256: str | None

    @property
    def run_id(self) -> str:
        return str(self.manifest.get("run_id"))


def _is_zero(value: Any) -> bool:
    """True only for the integer 0 (a bool, a float 0.0 or a missing value is not a verified zero)."""
    return isinstance(value, int) and not isinstance(value, bool) and value == 0


def _lock_after_count(manifest: Mapping[str, Any]) -> Any:
    lock = manifest.get("test_lock")
    return lock.get("access_count_after") if isinstance(lock, Mapping) else None


def load_completed_cv_run(run_dir: Path) -> CompletedCVRun:
    """Load a COMPLETE ``cv_v0`` run: kind, every unit done, no failure, ``cv/summary.json`` and
    ``calibration/temperature.json`` present (exit 2 otherwise); a run not verified free of test ids exits 4."""
    try:
        manifest = load_run_manifest(run_dir)
    except RunManifestError as exc:
        raise CliError(EXIT_CONFIG, str(exc)) from None
    if manifest.get("kind") != CV_MANIFEST_KIND:
        raise CliError(EXIT_CONFIG, f"The run directory is not a {CV_MANIFEST_KIND} run (kind {manifest.get('kind')!r}).")
    units = manifest.get("units")
    problems: list[str] = []
    if not isinstance(units, dict) or not isinstance(units.get("completed"), list):
        problems.append("no units recorded")
    else:
        if units.get("failed"):
            problems.append(f"{len(units['failed'])} failed unit(s)")
        if not isinstance(units.get("total"), int) or len(units["completed"]) != units["total"]:
            problems.append(f"{len(units['completed'])} of {units.get('total')} units completed")
    if manifest.get("status") != "completed":
        problems.append(f"manifest status {manifest.get('status')!r}")
    if problems:
        raise CliError(
            EXIT_CONFIG, "The CV run is incomplete (" + "; ".join(problems) + ").",
            {"error": "incomplete_run", "problems": problems, "message": "The CV run is incomplete."},
        )
    if manifest.get("test_ids_absent") is not True:
        raise CliError(EXIT_TEST_REFUSED, "The CV run was not verified free of test ids.")
    access_count = manifest.get("test_access_count")
    lock_after = _lock_after_count(manifest)
    if not _is_zero(access_count) or not _is_zero(lock_after):  # CR-01: never take such a run as complete
        raise CliError(
            EXIT_TEST_REFUSED, "The CV run recorded a held-out test access; it is never used.",
            {"error": "test_access_refused", "reason_code": "test_access_recorded",
             "message": "The CV run recorded a held-out test access; it is never used."},
        )
    summary = read_json_file(run_dir / "cv" / "summary.json", "cv/summary.json (run analyze_cv.py first)")
    temperature = read_json_file(
        run_dir / "calibration" / "temperature.json", "calibration/temperature.json (run analyze_cv.py first)"
    )
    analysis = manifest.get("analysis")
    probes_skipped = isinstance(analysis, Mapping) and analysis.get("probes") == "skipped"  # 09-12: only a skip is recorded
    bias: dict[str, Any] | None = {}
    for name in ("site_probe", "scanner_probe", "confounder_baselines"):
        path = run_dir / "bias" / f"{name}.json"
        if not path.is_file():
            if probes_skipped and name != "confounder_baselines":
                bias[name] = None  # a recorded --skip-probes analysis: the probe entries are null, the baselines stay required
                continue
            bias = None
            break
        bias[name] = read_json_file(path, f"bias/{name}.json")
    if bias is not None:
        flags = bias["confounder_baselines"].get("flags")
        bias["flags"] = list(flags) if isinstance(flags, list) else []
    protocol: dict[str, Any] | None = None
    protocol_sha: str | None = None
    try:
        raw = (run_dir / "eval_protocol.yaml").read_bytes()
        protocol_sha = hashlib.sha256(raw).hexdigest()
        loaded = yaml.safe_load(raw)
        protocol = loaded if isinstance(loaded, dict) else None
    except (OSError, yaml.YAMLError):
        protocol = None
    return CompletedCVRun(
        run_dir=run_dir, manifest=manifest, summary=summary, temperature=temperature, bias=bias,
        protocol=protocol, protocol_sha256=protocol_sha,
    )


def cv_best_epochs(cv_run: CompletedCVRun) -> list[int]:
    """The ``best_epoch`` of every completed unit of a CV run, as integers (07-27; GAP-1, D-12).

    Reads ``cv/fold_{fold}_rep_{repeat}/report.json`` of every ``units.completed`` entry (one per unit, the count
    must equal ``units.total``; each ``best_epoch`` an ``int`` >= 1, a bool refused). When ``cv/summary.json``
    carries ``best_epoch_distribution.values`` the multiset must equal the unit epochs: the summary stores them
    as floats (``40.0``), so each is compared as ``int(v)`` after checking ``v == int(v)``; a non-integral value
    is refused. Any problem exits 3; no completed unit exits 2. There is never a default list: this is the
    input of ``refit_rule.refit_epochs``.
    """
    units = cv_run.manifest.get("units")
    completed = units.get("completed") if isinstance(units, Mapping) else None
    total = units.get("total") if isinstance(units, Mapping) else None
    if not isinstance(completed, list) or not completed:
        raise CliError(EXIT_CONFIG, "The CV run has no completed unit; there is no default best-epoch list.")
    if not isinstance(total, int) or isinstance(total, bool) or len(completed) != total:
        raise CliError(EXIT_INTEGRITY, f"The CV run completed {len(completed)} of {total} units; every unit is needed.")
    seen: set[tuple[int, int]] = set()
    epochs: list[int] = []
    for entry in completed:
        repeat = entry.get("repeat") if isinstance(entry, Mapping) else None
        fold = entry.get("fold") if isinstance(entry, Mapping) else None
        if any(not isinstance(v, int) or isinstance(v, bool) or v < 0 for v in (repeat, fold)):
            raise CliError(EXIT_INTEGRITY, "A completed unit of the manifest lacks an integer repeat and fold.")
        if (repeat, fold) in seen:
            raise CliError(EXIT_INTEGRITY, "The manifest lists a unit twice.")
        seen.add((repeat, fold))
        report_path = Path(cv_run.run_dir) / "cv" / f"fold_{fold}_rep_{repeat}" / "report.json"
        try:
            report = json.loads(report_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raise CliError(EXIT_INTEGRITY, f"The report of unit repeat {repeat} fold {fold} is missing or not valid JSON.") from None
        best = report.get("best_epoch") if isinstance(report, dict) else None
        if not isinstance(best, int) or isinstance(best, bool) or best < 1:
            raise CliError(EXIT_INTEGRITY, f"The best_epoch of unit repeat {repeat} fold {fold} is not an integer >= 1.")
        epochs.append(best)
    distribution = cv_run.summary.get("best_epoch_distribution") if isinstance(cv_run.summary, Mapping) else None
    values = distribution.get("values") if isinstance(distribution, Mapping) else None
    if values is not None:
        if not isinstance(values, list):
            raise CliError(EXIT_INTEGRITY, "cv/summary.json best_epoch_distribution.values must be a list.")
        as_int: list[int] = []
        for v in values:
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v != int(v):
                raise CliError(EXIT_INTEGRITY, "cv/summary.json best_epoch_distribution.values holds a non-integral epoch.")
            as_int.append(int(v))
        if sorted(as_int) != sorted(epochs):
            raise CliError(EXIT_INTEGRITY, "The unit best epochs differ from cv/summary.json best_epoch_distribution.values.")
    return epochs


def load_run_task(manifest: Mapping[str, Any], run_dir: Path) -> TaskConfig:
    """The :class:`TaskConfig` a CV run trained on: the run's config copy, its ``task_config`` reference resolved
    against the config's recorded original location (the ``analyze_cv.py`` convention)."""
    config_copy = run_dir / "config.yaml"
    recorded = manifest.get("config") if isinstance(manifest.get("config"), dict) else {}
    cfg = load_cv_config(config_copy)
    original = resolve_recorded_path(recorded.get("path"))
    try:
        return load_task_config(resolve_ref(original, cfg["task_config"]))
    except (TaskConfigError, OSError):
        raise CliError(EXIT_CONFIG, "The task config of the CV run cannot be read.") from None


# --------------------------------------------------------------------------- unit-loop helpers (09-14; DR-12)
# Promoted unchanged from run_cv.py so run_cv.py and run_ablation.py share one implementation of resume, OOF
# aggregation, the lease session and the final scan. run_cv.py keeps its private names as aliases of these.


def write_jsonl_atomic(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".tmp{os.getpid()}")
    try:
        tmp.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


@contextlib.contextmanager
def runtime_errors() -> Iterator[None]:
    """Map the typed runtime failures of feature resolution, the lease and the units onto the D-05 exit table."""
    try:
        yield
    except GpuBusyError as exc:
        raise CliError(
            GPU_BUSY_EXIT_CODE, str(exc), {"error": "gpu_busy", "reason": exc.reason, "message": str(exc)}
        ) from None
    except TestAccessRefused as exc:
        raise CliError(
            EXIT_TEST_REFUSED, str(exc),
            {"error": "test_access_refused", "reason_code": exc.reason_code, "message": str(exc)},
        ) from None
    except MissingFeaturesError as exc:
        raise CliError(
            EXIT_MISSING_FEATURES, str(exc),
            {"error": "missing_features", "n_missing": exc.n_missing, "message": str(exc)},
        ) from None
    except FeatureIdentityError:
        raise CliError(EXIT_INTEGRITY, "Selected feature caches mix encoders or patch definitions.") from None
    except GpuLeaseConfigError as exc:
        raise CliError(EXIT_CONFIG, str(exc)) from None
    except ValueError as exc:
        raise CliError(EXIT_CONFIG, str(exc)) from None


def unit_complete(spec: Any, config_sha256: str) -> bool:
    """A unit is reusable on ``--resume`` when its report (same config sha), OOF rows and checkpoint exist."""
    unit_dir = Path(spec.unit_dir)
    try:
        report = json.loads((unit_dir / "report.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return (
        isinstance(report, dict)
        and report.get("schema") == CV_UNIT_REPORT_SCHEMA
        and report.get("config_sha256") == config_sha256
        and (unit_dir / "oof.jsonl").is_file()
        and (unit_dir / "checkpoint" / spec.model_id / CHECKPOINT_JSON).is_file()
        and not (unit_dir / "failure.json").exists()
    )


def reset_unit_dir(spec: Any, cv_dir: Path) -> None:
    """Remove the leftovers of an unfinished or failed unit (inside ``<run dir>/cv`` only) before it is retrained."""
    unit_dir = Path(spec.unit_dir).resolve()
    if not unit_dir.is_relative_to(cv_dir.resolve()) or unit_dir == cv_dir.resolve():
        raise CliError(EXIT_INTEGRITY, "A unit directory lies outside the run's cv directory.")
    if unit_dir.exists():
        shutil.rmtree(unit_dir)


def write_unit_failure(spec: Any, exc: TrainingDivergedError) -> None:
    unit_dir = Path(spec.unit_dir)
    unit_dir.mkdir(parents=True, exist_ok=True)
    record = {"status": "diverged", "stage": exc.stage, "unit": {"repeat": spec.repeat, "fold": spec.fold}}
    (unit_dir / "failure.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")


def check_no_test_ids(specs: list[Any], inputs: CVInputs) -> None:
    """D-03(c) before anything trains: no unit may carry a held-out slide id in any role (exit 4)."""
    test = set(inputs.test_ids)
    bad = sorted({(s.repeat, s.fold) for s in specs if test & {*s.train_ids, *s.inner_val_ids, *s.outer_val_ids}})
    if bad:
        message = f"{len(bad)} CV unit(s) carry a held-out test slide id; the test set is locked."
        raise CliError(
            EXIT_TEST_REFUSED, message,
            {"error": "test_access_refused", "reason_code": "test_id_in_training_sets", "message": message},
        )


def preflight_features(ctx: Any, inputs: CVInputs) -> None:
    """Resolve every DEVELOPMENT slide at its pinned extraction before the lease or any training (exit 6)."""
    _, missing, _ = resolve_bags(
        ctx.processed_dir, ctx.dataset, list(inputs.dev_ids), list(ctx.selectors),
        extraction_ids=ctx.extraction_ids,
    )
    if missing:
        raise MissingFeaturesError(len(missing), {"dev": missing})


def aggregate_oof(run_dir: Path, specs: list[Any], inputs: CVInputs) -> list[dict[str, Any]]:
    """Rebuild ``cv/oof_predictions.jsonl`` from the per-unit ``oof.jsonl`` files (sorted by repeat, fold, slide)."""
    rows: list[dict[str, Any]] = []
    for spec in specs:
        path = Path(spec.unit_dir) / "oof.jsonl"
        if path.is_file():
            rows.extend(read_jsonl(path))
    rows.sort(key=lambda r: (r["repeat"], r["fold"], r["slide_id"]))
    dev = set(inputs.dev_ids)
    n_folds = inputs.split.config.n_folds
    by_repeat: dict[int, list[dict[str, Any]]] = {}
    for row in rows:
        by_repeat.setdefault(row["repeat"], []).append(row)
    for repeat, repeat_rows in by_repeat.items():
        slides = [r["slide_id"] for r in repeat_rows]
        if len(set(slides)) != len(slides):
            raise CliError(EXIT_INTEGRITY, f"repeat {repeat}: a development slide has more than one OOF row.")
        if not set(slides) <= dev:
            raise CliError(EXIT_INTEGRITY, f"repeat {repeat}: OOF rows outside the development set.")
        if len({r["fold"] for r in repeat_rows}) == n_folds and set(slides) != dev:
            raise CliError(EXIT_INTEGRITY, f"repeat {repeat}: the OOF rows do not cover every development slide once.")
    write_jsonl_atomic(run_dir / "cv" / "oof_predictions.jsonl", rows)
    return rows


def open_gpu_session(
    ctx: Any, lease_cfg: tuple[str, float, str | None, float], *, holder_id: str, purpose: str
) -> Any:
    """The ONE GPU session of an invocation (lease, Ollama unload, VRAM headroom); units never acquire (D-16).

    ``holder_id`` and ``purpose`` identify the calling CLI in the lease file (``run_cv:<pid>`` / ``cv_training``).
    """
    mode, wait_s, ollama_host, min_free_gib = lease_cfg
    return gpu_session(
        device=ctx.training_config.device,
        mode=mode,
        holder_kind="cli",
        holder_id=holder_id,
        purpose=purpose,
        wait_s=wait_s,
        ollama_host=ollama_host,
        min_free_bytes=int(min_free_gib * 1024**3),
    )


def lease_block(lease_summary: Mapping[str, Any], hold_s: float) -> dict[str, Any]:
    return {
        "mode": "per_invocation" if lease_summary["required"] else "not_required",
        "lease_mode": lease_summary["mode"],
        "wait_s": lease_summary["waited_s"],
        "hold_s": round(hold_s, 3),
        "unload": lease_summary["unload"],
        "headroom": lease_summary["headroom"],
    }


def lock_block(before: Mapping[str, Any], after: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "task_id": before["task_id"],
        "test_set_sha256": before["test_set_sha256"],
        "lock_file_rel": before["lock_file_rel"],
        "access_count_before": before["access_count"],
        "access_count_after": after["access_count"],
    }


def final_scan(run_dir: Path, inputs: CVInputs, *, scan: Any = None) -> None:
    """Scan the finished run directory for test ids / TCGA identifiers (exit 4); scan only (CR-01).

    ``scan`` defaults to :func:`~wsi_ai.evaluation.cv_analysis.scan_run_dir`; run_cv.py passes its own module-level
    reference so a test that patches ``run_cv.scan_run_dir`` keeps steering the scan.

    The lock-count comparison is decided by the caller BEFORE the manifest is written. A clean scan records
    ``test_ids_absent``; a dirty one rewrites the status to ``refused_test_ids`` so the run can never load as complete.
    """
    scan_result = (scan or scan_run_dir)(
        run_dir, test_slide_ids=inputs.test_ids, test_patient_keys=inputs.test_patient_keys, check_test_ids=True
    )
    if scan_result["clean"]:
        update_run_manifest(run_dir, test_ids_absent=True)
        return
    update_run_manifest(run_dir, test_ids_absent=False, status="refused_test_ids")
    message = "The run directory holds test ids or TCGA identifiers."
    raise CliError(
        EXIT_TEST_REFUSED, message,
        {"error": "test_ids_in_run_dir", "n_test_id_hits": len(scan_result["test_id_hits"]),
         "n_identifier_hits": len(scan_result["identifier_hits"]), "message": message},
    )


def lock_changed(lock_before: Mapping[str, Any], lock_after: Mapping[str, Any]) -> bool:
    return lock_after["access_count"] != lock_before["access_count"]


def raise_lock_changed() -> None:
    message = "The held-out test lock count changed during the run."
    raise CliError(
        EXIT_TEST_REFUSED, message,
        {"error": "test_access_refused", "reason_code": "test_lock_changed", "message": message},
    )
