"""Trained-checkpoint contract, safe loading, and compatibility checks.

A checkpoint directory contains::

    checkpoint.json     the contract (task, labels, architecture, encoder,
                        patch/feature configuration, training provenance,
                        software versions, weights SHA-256)
    model_weights.pt    the model ``state_dict`` only

Loading policy:

* ``checkpoint.json`` is validated before any weights are read.
* The weights file must match the SHA-256 recorded in the contract.
* Weights are loaded with ``torch.load(..., weights_only=True)``, which only
  reconstructs tensors and primitive containers — no arbitrary Python objects.
* Checkpoints are only loaded from a configured, trusted local registry
  directory (see ``model_registry``); API callers pass a ``model_id``, never
  a path.

The contract parsing and compatibility checks in this module do not import
PyTorch, so the API process can validate checkpoints without it.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import shutil
import time
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from wsi_ai.tasks.task_config import validate_label_mapping

CHECKPOINT_FORMAT_VERSION = "1.2"
SUPPORTED_FORMAT_VERSIONS = ("1.0", "1.1", "1.2")
CHECKPOINT_JSON = "checkpoint.json"
WEIGHTS_FILE = "model_weights.pt"
MODEL_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.\-]{0,127}$")
DUAL_PATH_ARCHITECTURE = "dual_path_abmil"
CONTEXT_MIL_ARCHITECTURE = "context_mil"
CONTEXT_MIL_STUB_ARCHITECTURE = "context_mil_stub"
SUPPORTED_ARCHITECTURES = ("abmil", DUAL_PATH_ARCHITECTURE, CONTEXT_MIL_ARCHITECTURE, CONTEXT_MIL_STUB_ARCHITECTURE)

# AGDPF-WSI dual-path model (Phase 9, D-05): plain constants so the API process can validate
# a dual-path contract without importing torch (the model lives in ``wsi_ai.models.dual_path``).
DUAL_PATH_BRANCH_ROLES = ("cnn", "transformer")
DUAL_PATH_FUSIONS = ("concat", "concat_channel_attention", "concat_residual_mlp", "late_channel_attention")

# Contract 1.1 (D-17, D-18): an ordered ``encoders`` list replaces the single ``encoder``
# (which stays as a mirror of ``encoders[0]`` for the Phase 3 readers), plus an optional
# ``calibration`` block.
FEATURE_COMPOSITION = "concat_in_encoder_order"
ENCODER_IDENTITY_KEYS = ("encoder_id", "encoder_version", "encoder_weights_sha256", "preprocessing_fingerprint")
ENCODER_ENTRY_KEYS = ("role", *ENCODER_IDENTITY_KEYS, "embedding_dim", "license")
ENCODER_ROLE_PATTERN = re.compile(r"^[a-z][a-z0-9_]{0,31}$")
DEFAULT_ENCODER_ROLE = "primary"
CALIBRATION_METHODS = ("temperature",)
MAX_CALIBRATION_TEMPERATURE = 1000.0
_SHA256_HEX = re.compile(r"[0-9a-f]{64}")
# Keys that exist only in format 1.1 and are never written to (or accepted in) a 1.0 file.
_V11_ONLY_KEYS = ("encoders", "feature_composition", "calibration")
_V12_ONLY_KEYS = ("requires_coords", "coord_unit", "ordering", "supports_exact_contribution", "permutation_invariant")
# Torch-free mirror of the 19-S2b identity mixer's runtime contract (ADR-74 D3).
IDENTITY_MIXER_CONTRACT = (False, "grid", "identity", True, True)
LEGACY_MIL_CONTRACT = (False, True, True)  # requires_coords, exact contribution, permutation invariant

PROVENANCE_TRAINED = "trained_on_labeled_data"
PROVENANCE_SYNTHETIC = "synthetic_test_fixture"
VALID_PROVENANCE = (PROVENANCE_TRAINED, PROVENANCE_SYNTHETIC)

# Patch-extraction fields that define the physical meaning of a patch.
PATCH_SIGNATURE_FIELDS = (
    "resolution_mode", "output_width", "output_height",
    "target_mpp_x", "target_mpp_y", "native_level",
)


class CheckpointError(RuntimeError):
    """The checkpoint is invalid or cannot be loaded."""


class IncompatibleCheckpointError(CheckpointError):
    """The checkpoint cannot be applied to the given features/patches."""


@dataclass
class CheckpointContract:
    model_id: str
    model_version: str
    architecture: str
    model_config: dict[str, Any]
    task: dict[str, Any]
    embedding_dim: int
    encoder: dict[str, Any]
    patch_extraction: dict[str, Any]
    feature_algorithm: dict[str, str]
    training: dict[str, Any]
    software: dict[str, Any]
    provenance: str
    weights_file: str = WEIGHTS_FILE
    weights_sha256: str | None = None
    created_at: str | None = None
    format_version: str | None = None
    notes: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)
    # -- format 1.1 --------------------------------------------------------------
    encoders: list[dict[str, Any]] | None = None
    feature_composition: str | None = None
    calibration: dict[str, Any] | None = None
    # -- format 1.2 --------------------------------------------------------------
    requires_coords: bool | None = None
    coord_unit: str | None = None
    ordering: str | None = None
    supports_exact_contribution: bool | None = None
    permutation_invariant: bool | None = None

    def __post_init__(self) -> None:
        """Normalise the 1.1 fields. Tolerant by design: malformed input is reported by validate()."""
        if self.format_version is None:
            # Existing ABMIL/dual-path construction remains 1.1. A new context model uses 1.2.
            self.format_version = CHECKPOINT_FORMAT_VERSION if self.architecture == CONTEXT_MIL_ARCHITECTURE else "1.1"
        if self.encoders is None and isinstance(self.encoder, dict):
            self.encoders = [{
                "role": DEFAULT_ENCODER_ROLE,
                **{key: self.encoder.get(key) for key in ENCODER_IDENTITY_KEYS},
                "embedding_dim": self.embedding_dim,
                "license": _encoder_license(self.encoder.get("encoder_id")),
            }]
        if self.format_version in ("1.1", "1.2") and self.feature_composition is None:
            self.feature_composition = FEATURE_COMPOSITION

    # -- convenience -----------------------------------------------------------
    @property
    def label_mapping(self) -> dict[str, int]:
        return {str(k): int(v) for k, v in self.task["label_mapping"].items()}

    @property
    def class_names(self) -> list[str]:
        return [n for n, _ in sorted(self.label_mapping.items(), key=lambda kv: kv[1])]

    @property
    def num_classes(self) -> int:
        return int(self.task["num_classes"])

    @property
    def is_synthetic(self) -> bool:
        return self.provenance == PROVENANCE_SYNTHETIC

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        if self.format_version == "1.0":
            for key in _V11_ONLY_KEYS:
                data.pop(key, None)
        if self.format_version in ("1.0", "1.1"):
            for key in _V12_ONLY_KEYS:
                data.pop(key, None)
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> CheckpointContract:
        known = set(cls.__dataclass_fields__)
        missing = [
            k for k in ("model_id", "model_version", "architecture", "model_config", "task",
                        "embedding_dim", "encoder", "patch_extraction", "feature_algorithm",
                        "training", "software", "provenance")
            if k not in data
        ]
        if missing:
            raise CheckpointError(f"checkpoint.json is missing keys: {missing}.")
        if data.get("format_version") == "1.0":
            extra_keys = [k for k in ("encoders", "calibration") if k in data]
            if extra_keys:
                raise CheckpointError(f"A format 1.0 checkpoint.json must not contain {extra_keys}.")
        return cls(**{k: v for k, v in data.items() if k in known})

    def validate(self) -> list[str]:
        """Return every contract problem; malformed JSON shapes become errors, never exceptions."""
        shape_errors = [
            f"{name} must be a mapping."
            for name in ("task", "model_config", "encoder", "patch_extraction", "training")
            if not isinstance(getattr(self, name), dict)
        ]
        if shape_errors:
            return shape_errors
        try:
            return self._validate_core()
        except (TypeError, ValueError, AttributeError) as exc:
            return [f"checkpoint contract has malformed values ({type(exc).__name__}: {exc})."]

    def _validate_core(self) -> list[str]:
        errors: list[str] = []
        if self.format_version not in SUPPORTED_FORMAT_VERSIONS:
            errors.append(f"Unsupported checkpoint format_version '{self.format_version}'.")
        if not MODEL_ID_PATTERN.fullmatch(self.model_id or ""):
            errors.append(f"Invalid model_id '{self.model_id}'.")
        if self.architecture not in SUPPORTED_ARCHITECTURES:
            errors.append(f"Unsupported architecture '{self.architecture}'.")
        if self.provenance not in VALID_PROVENANCE:
            errors.append(f"Unknown provenance '{self.provenance}'.")
        mapping = self.task.get("label_mapping")
        if not isinstance(mapping, dict):
            errors.append("task.label_mapping is missing.")
        else:
            errors.extend(validate_label_mapping(mapping))
            if int(self.task.get("num_classes", -1)) != len(mapping):
                errors.append("task.num_classes does not match label_mapping.")
            if int(self.model_config.get("num_classes", -1)) != len(mapping):
                errors.append("model_config.num_classes does not match label_mapping.")
        if not self.task.get("task_id"):
            errors.append("task.task_id is missing.")
        if int(self.model_config.get("in_dim", -1)) != int(self.embedding_dim):
            errors.append("model_config.in_dim does not match embedding_dim.")
        for key in ("encoder_id", "encoder_version", "encoder_weights_sha256", "preprocessing_fingerprint"):
            if not self.encoder.get(key):
                errors.append(f"encoder.{key} is missing.")
        for key in PATCH_SIGNATURE_FIELDS:
            if key not in self.patch_extraction:
                errors.append(f"patch_extraction.{key} is missing.")
        if self.format_version in ("1.1", "1.2"):
            errors.extend(self._validate_v11())
        if self.architecture == DUAL_PATH_ARCHITECTURE:
            errors.extend(self._validate_dual_path())
        if self.architecture == CONTEXT_MIL_ARCHITECTURE:
            errors.extend(self._validate_context_mil())
        if self.architecture == CONTEXT_MIL_STUB_ARCHITECTURE:
            errors.extend(self._validate_context_mil_stub())
        return errors

    def _validate_context_mil(self) -> list[str]:
        """Validate the new architecture without importing torch or mixer modules."""
        errors: list[str] = []
        if self.format_version != "1.2":
            errors.append("architecture 'context_mil' requires checkpoint format_version '1.2'.")
        cfg = self.model_config
        mixer = cfg.get("mixer")
        if mixer not in ("identity", "transmil", "transmil_orig", "mamba"):
            errors.append("model_config.mixer must be identity, transmil, transmil_orig or mamba.")
        if not isinstance(cfg.get("mixer_config"), dict):
            errors.append("model_config.mixer_config must be a mapping.")
        if not isinstance(cfg.get("max_full_bag"), int) or isinstance(cfg.get("max_full_bag"), bool) or cfg["max_full_bag"] < 1:
            errors.append("model_config.max_full_bag must be a positive integer.")
        for key in ("requires_coords", "supports_exact_contribution", "permutation_invariant"):
            if not isinstance(getattr(self, key), bool):
                errors.append(f"{key} must be a boolean in format 1.2.")
        if self.coord_unit != "grid":
            errors.append("coord_unit must be 'grid' in format 1.2.")
        if not isinstance(self.ordering, str) or not self.ordering:
            errors.append("ordering must be a non-empty string in format 1.2.")
        if mixer == "identity":
            actual = (self.requires_coords, self.coord_unit, self.ordering,
                      self.supports_exact_contribution, self.permutation_invariant)
            if actual != IDENTITY_MIXER_CONTRACT:
                errors.append("Identity mixer checkpoint flags do not match its runtime contract.")
            if cfg.get("mixer_config") != {}:
                errors.append("Identity mixer model_config.mixer_config must be empty.")
        if mixer == "transmil_orig":
            actual = (self.requires_coords, self.coord_unit, self.ordering,
                      self.supports_exact_contribution, self.permutation_invariant)
            if actual != (False, "grid", "input_order_square", False, False):
                errors.append("T1-orig checkpoint flags do not match its runtime contract.")
            if cfg.get("mixer_config") != {}:
                errors.append("T1-orig model_config.mixer_config must be empty.")
        return errors

    def _validate_v11(self) -> list[str]:
        """Rules that only exist in format 1.1 (D-18). Never raises on malformed input."""
        errors: list[str] = []
        encoders = self.encoders
        if not isinstance(encoders, list) or not encoders:
            errors.append("encoders must be a non-empty list.")
        else:
            roles: set[str] = set()
            dims: list[int] = []
            for i, entry in enumerate(encoders):
                where = f"encoders[{i}]"
                if not isinstance(entry, dict):
                    errors.append(f"{where} must be a mapping.")
                    continue
                missing = [k for k in ENCODER_ENTRY_KEYS if k not in entry]
                if missing:
                    errors.append(f"{where} is missing keys: {missing}.")
                for key in ENCODER_IDENTITY_KEYS:
                    if key in entry and not (isinstance(entry[key], str) and entry[key]):
                        errors.append(f"{where}.{key} must be a non-empty string.")
                role = entry.get("role")
                if not isinstance(role, str) or not ENCODER_ROLE_PATTERN.fullmatch(role):
                    errors.append(f"{where}.role must match {ENCODER_ROLE_PATTERN.pattern}.")
                elif role in roles:
                    errors.append(f"{where}.role '{role}' is repeated.")
                else:
                    roles.add(role)
                dim = entry.get("embedding_dim")
                if isinstance(dim, int) and not isinstance(dim, bool) and dim >= 1:
                    dims.append(dim)
                else:
                    errors.append(f"{where}.embedding_dim must be an integer >= 1.")
                if entry.get("license") is not None and not isinstance(entry["license"], str):
                    errors.append(f"{where}.license must be a string or null.")
            if len(dims) == len(encoders) and sum(dims) != self.embedding_dim:
                errors.append(
                    f"The encoders' embedding_dim values sum to {sum(dims)}, not embedding_dim {self.embedding_dim}."
                )
            first = encoders[0]
            if isinstance(first, dict) and isinstance(self.encoder, dict):
                for key in ENCODER_IDENTITY_KEYS:
                    if self.encoder.get(key) != first.get(key):
                        errors.append(f"encoder.{key} does not match encoders[0].{key}.")
        if self.feature_composition != FEATURE_COMPOSITION:
            errors.append(f"feature_composition must be '{FEATURE_COMPOSITION}'.")
        if self.calibration is not None:
            errors.extend(_validate_calibration(self.calibration))
        cv = self.training.get("cv") if isinstance(self.training, dict) else None
        if cv is not None:
            if not isinstance(cv, dict):
                errors.append("training.cv must be a mapping.")
            elif not (isinstance(cv.get("cv_split_sha256"), str) and _SHA256_HEX.fullmatch(cv["cv_split_sha256"])):
                errors.append("training.cv.cv_split_sha256 must be a 64-character lower-case hex digest.")
        return errors

    def _validate_dual_path(self) -> list[str]:
        """Rules that only exist for ``dual_path_abmil`` (D-13). Reads dicts only, never raises, never imports torch.

        The legacy ``encoder`` == ``encoders[0]`` mirror rule stays in :meth:`_validate_v11` (its single source).
        """
        errors: list[str] = []
        cfg = self.model_config
        if self.format_version != "1.1":
            errors.append(
                f"architecture '{DUAL_PATH_ARCHITECTURE}' requires checkpoint format_version '1.1', "
                f"got '{self.format_version}'."
            )
        roles = cfg.get("branch_roles")
        dims = cfg.get("branch_dims")
        roles_ok = (
            isinstance(roles, (list, tuple))
            and len(roles) in (1, 2)
            and all(isinstance(r, str) for r in roles)
        )
        if not roles_ok:
            errors.append("model_config.branch_roles must be a list of 1 or 2 role names.")
        else:
            if len(set(roles)) != len(roles):
                errors.append(f"model_config.branch_roles must be unique, got {list(roles)}.")
            unknown = [r for r in roles if r not in DUAL_PATH_BRANCH_ROLES]
            if unknown:
                errors.append(f"model_config.branch_roles {unknown} not in {list(DUAL_PATH_BRANCH_ROLES)}.")
        dims_ok = (
            isinstance(dims, (list, tuple))
            and len(dims) >= 1
            and all(isinstance(d, int) and not isinstance(d, bool) and d >= 1 for d in dims)
        )
        if not dims_ok:
            errors.append("model_config.branch_dims must be a list of integers >= 1.")
        elif roles_ok and len(dims) != len(roles):
            errors.append(
                f"model_config.branch_dims has {len(dims)} entries but branch_roles has {len(roles)}."
            )
        if dims_ok:
            total = sum(dims)
            if total != self.embedding_dim:
                errors.append(f"model_config.branch_dims sum to {total}, not embedding_dim {self.embedding_dim}.")
            if total != cfg.get("in_dim"):
                errors.append(f"model_config.branch_dims sum to {total}, not model_config.in_dim {cfg.get('in_dim')}.")
        encoders = self.encoders
        if isinstance(encoders, list) and roles_ok:
            if len(encoders) != len(roles):
                errors.append(f"encoders has {len(encoders)} entries but model_config.branch_roles has {len(roles)}.")
            for k, (entry, role) in enumerate(zip(encoders, roles)):
                if not isinstance(entry, dict):
                    continue
                if entry.get("role") != role:
                    errors.append(
                        f"encoders[{k}].role {entry.get('role')!r} does not match model_config.branch_roles[{k}] "
                        f"{role!r}."
                    )
                if dims_ok and k < len(dims) and entry.get("embedding_dim") != dims[k]:
                    errors.append(
                        f"encoders[{k}].embedding_dim {entry.get('embedding_dim')!r} does not match "
                        f"model_config.branch_dims[{k}] {dims[k]}."
                    )
        fusion = cfg.get("fusion")
        scope = cfg.get("fusion_scope")
        if fusion not in DUAL_PATH_FUSIONS:
            errors.append(f"model_config.fusion {fusion!r} not in {list(DUAL_PATH_FUSIONS)}.")
        else:
            if roles_ok and len(roles) == 1 and fusion != "concat":
                errors.append(f"model_config.fusion must be 'concat' with a single branch, got '{fusion}'.")
            expected_scope = "bag" if fusion == "late_channel_attention" else "instance"
            if scope != expected_scope:
                errors.append(
                    f"model_config.fusion_scope must be '{expected_scope}' for fusion '{fusion}', got {scope!r}."
                )
            if fusion in ("concat_channel_attention", "concat_residual_mlp"):
                align, reduction = cfg.get("align_dim"), cfg.get("ca_reduction")
                positive = all(isinstance(v, int) and not isinstance(v, bool) and v >= 1 for v in (align, reduction))
                if not positive:
                    errors.append("model_config.align_dim and model_config.ca_reduction must be integers >= 1.")
                elif roles_ok and (align * len(roles)) % reduction != 0:
                    errors.append(
                        f"model_config.ca_reduction {reduction} must divide align_dim * branches "
                        f"{align * len(roles)}."
                    )
        return errors

    def _validate_context_mil_stub(self) -> list[str]:
        """Rules that only exist for ``context_mil_stub`` (19-S2b stub of ADR-74).

        Reads dicts only, never raises, never imports torch. The stub keeps
        checkpoint format 1.1 (single encoder): only the mixer selection is
        validated here, nothing else changes for abmil/dual_path.
        """
        errors: list[str] = []
        cfg = self.model_config
        if cfg.get("mixer") != "mamba":
            errors.append(f"model_config.mixer {cfg.get('mixer')!r} not in ['mamba'].")
        if not isinstance(cfg.get("mixer_config"), dict):
            errors.append("model_config.mixer_config must be a mapping.")
        return errors

    def summary(self) -> dict[str, Any]:
        return {
            "model_id": self.model_id,
            "model_version": self.model_version,
            "format_version": self.format_version,
            "architecture": self.architecture,
            "task_id": self.task.get("task_id"),
            "task_name": self.task.get("task_name"),
            "class_names": self.class_names,
            "num_classes": self.num_classes,
            "embedding_dim": self.embedding_dim,
            "encoder_id": self.encoder.get("encoder_id"),
            "encoder_version": self.encoder.get("encoder_version"),
            "encoder_ids": [e.get("encoder_id") for e in self.encoders or []],
            "calibrated": self.calibration is not None,
            "fusion": self.model_config.get("fusion") if self.architecture == DUAL_PATH_ARCHITECTURE else None,
            "patch_extraction": {k: self.patch_extraction.get(k) for k in PATCH_SIGNATURE_FIELDS},
            "provenance": self.provenance,
            "selection_metric": self.training.get("selection_metric"),
            "created_at": self.created_at,
        }


# --------------------------------------------------------------------------- #
# Compatibility
# --------------------------------------------------------------------------- #
def patch_signature(extraction_config: dict[str, Any]) -> dict[str, Any]:
    return {k: extraction_config.get(k) for k in PATCH_SIGNATURE_FIELDS}


def check_patch_compatibility(contract: CheckpointContract, extraction_config: dict[str, Any]) -> list[str]:
    """Patches must have the same physical definition the model was trained on."""
    problems: list[str] = []
    expected = contract.patch_extraction
    actual = patch_signature(extraction_config)
    mode = expected.get("resolution_mode")
    compare = ["resolution_mode", "output_width", "output_height"]
    compare += ["target_mpp_x", "target_mpp_y"] if mode == "target_mpp" else ["native_level"]
    for key in compare:
        a, e = actual.get(key), expected.get(key)
        if isinstance(a, float) or isinstance(e, float):
            same = a is not None and e is not None and math.isclose(float(a), float(e), rel_tol=1e-6)
        else:
            same = a == e
        if not same:
            problems.append(f"patch {key}: model expects {e!r}, patches have {a!r}")
    return problems


def check_features_compatibility(contract: CheckpointContract, manifests: Sequence[Mapping[str, Any]]) -> list[str]:
    """All conditions under which the model may consume these feature caches (one per contract encoder).

    Manifests are matched to ``contract.encoders`` by position. Problems carry a ``part k (<role>): `` prefix
    only when there are two or more parts, so the one-part strings equal the Phase 3 ones. A part-count
    mismatch is returned alone (never raised). Cross-part rules (same slide, slide version, extraction,
    manifest and patch count) are checked last.
    """
    encoders = list(contract.encoders or [])
    if len(manifests) != len(encoders):
        return [f"feature parts: model expects {len(encoders)} part(s), got {len(manifests)}"]
    multi = len(manifests) >= 2
    problems: list[str] = []
    for k, (manifest, encoder) in enumerate(zip(manifests, encoders)):
        prefix = f"part {k} ({encoder.get('role')}): " if multi else ""
        identity = manifest.get("identity", {})
        for key in ENCODER_IDENTITY_KEYS:
            if identity.get(key) != encoder.get(key):
                problems.append(
                    f"{prefix}{key}: model expects {encoder.get(key)!r}, features have {identity.get(key)!r}"
                )
        for key in ("feature_algorithm", "feature_algorithm_version"):
            want = contract.feature_algorithm.get("name" if key == "feature_algorithm" else "version")
            if identity.get(key) != want:
                problems.append(f"{prefix}{key}: model expects {want!r}, features have {identity.get(key)!r}")
        if int(manifest.get("embedding_dim", -1)) != int(encoder.get("embedding_dim", -1)):
            problems.append(
                f"{prefix}embedding_dim: model expects {encoder.get('embedding_dim')}, features have "
                f"{manifest.get('embedding_dim')}"
            )
        source = manifest.get("source_patch_manifest", {})
        problems.extend(
            f"{prefix}{p}" for p in check_patch_compatibility(contract, source.get("extraction_config", {}))
        )
    problems.extend(cross_part_problems(manifests))
    return problems


def check_feature_compatibility(contract: CheckpointContract, feature_manifest: dict[str, Any]) -> list[str]:
    """One-part wrapper of :func:`check_features_compatibility` (strings unchanged since Phase 3)."""
    return check_features_compatibility(contract, [feature_manifest])


# Keys that must be identical across the parts of one bag: the parts are the SAME slide, the SAME
# slide file version and the SAME patch extraction (so row i of every part is the same patch).
CROSS_PART_IDENTITY_KEYS = ("slide_id", "slide_version", "extraction_id", "manifest_fingerprint")


def cross_part_problems(manifests: Sequence[Mapping[str, Any]]) -> list[str]:
    """Conditions under which feature caches may NOT be concatenated into one bag (R-07).

    One message per differing key, naming it. Fewer than two parts have nothing to disagree about.
    """
    problems: list[str] = []
    if len(manifests) < 2:
        return problems
    for key in CROSS_PART_IDENTITY_KEYS:
        values = [(m.get("identity") or {}).get(key) for m in manifests]
        if any(v != values[0] for v in values[1:]):
            problems.append(f"{key}: parts disagree {values!r}")
    counts = [m.get("patch_count") for m in manifests]
    if any(c != counts[0] for c in counts[1:]):
        problems.append(f"patch_count: parts disagree {counts!r}")
    return problems


# --------------------------------------------------------------------------- #
# Save / load
# --------------------------------------------------------------------------- #
def read_contract(directory: Path) -> CheckpointContract:
    path = Path(directory) / CHECKPOINT_JSON
    if not path.is_file():
        raise CheckpointError(f"No {CHECKPOINT_JSON} in checkpoint '{Path(directory).name}'.")
    try:
        data = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError) as exc:
        raise CheckpointError(f"{CHECKPOINT_JSON} is unreadable.") from exc
    try:
        contract = CheckpointContract.from_dict(data)
        errors = contract.validate()
    except (TypeError, ValueError, AttributeError) as exc:
        raise CheckpointError(f"{CHECKPOINT_JSON} has malformed values ({type(exc).__name__}).") from exc
    if errors:
        raise CheckpointError("Invalid checkpoint contract: " + "; ".join(errors))
    return contract


def save_checkpoint(directory: Path, contract: CheckpointContract, model) -> CheckpointContract:
    """Write weights + contract into ``directory`` (atomically published)."""
    import torch

    from wsi_ai.imaging.patch_manifest import atomic_publish_dir

    directory = Path(directory)
    directory.parent.mkdir(parents=True, exist_ok=True)
    tmp = directory.parent / f".{directory.name}.tmp-{uuid.uuid4().hex[:8]}"
    tmp.mkdir()
    try:
        state = {k: v.detach().cpu() for k, v in model.state_dict().items()}
        weights_path = tmp / WEIGHTS_FILE
        torch.save(state, str(weights_path))
        contract.weights_file = WEIGHTS_FILE
        contract.weights_sha256 = _sha256(weights_path)
        contract.created_at = contract.created_at or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        errors = contract.validate()
        if errors:
            raise CheckpointError("Refusing to save invalid contract: " + "; ".join(errors))
        (tmp / CHECKPOINT_JSON).write_text(json.dumps(contract.to_dict(), indent=2))
        atomic_publish_dir(tmp, directory)
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    return contract


def load_checkpoint(directory: Path, *, device: str = "cpu", allow_synthetic: bool = False):
    """Validate and load a checkpoint. Returns ``(contract, model)`` in eval mode."""
    import torch

    from wsi_ai.models.factory import build_model

    directory = Path(directory)
    contract = read_contract(directory)
    if contract.is_synthetic and not allow_synthetic:
        raise CheckpointError(
            f"Checkpoint '{contract.model_id}' is a synthetic test fixture and cannot be used "
            "for real predictions."
        )
    weights_path = directory / contract.weights_file
    if weights_path.parent != directory or not weights_path.is_file():
        raise CheckpointError("Checkpoint weights file is missing.")
    if _sha256(weights_path) != contract.weights_sha256:
        raise CheckpointError("Checkpoint weights do not match the SHA-256 in checkpoint.json.")

    state = torch.load(str(weights_path), map_location="cpu", weights_only=True)
    if not isinstance(state, dict) or not all(isinstance(v, torch.Tensor) for v in state.values()):
        raise CheckpointError("Checkpoint weights are not a plain tensor state_dict.")
    model = build_model(contract.architecture, contract.model_config)
    try:
        model.load_state_dict(state, strict=True)
    except RuntimeError as exc:
        raise CheckpointError(f"Weights do not match the declared architecture: {exc}") from exc
    return contract, model.to(device).eval()


def software_versions() -> dict[str, str | None]:
    import platform

    import numpy as np

    import wsi_ai

    try:
        import torch

        torch_version = torch.__version__
    except ImportError:  # pragma: no cover
        torch_version = None
    return {
        "python": platform.python_version(),
        "torch": torch_version,
        "numpy": np.__version__,
        "wsi_ai": wsi_ai.__version__,
    }


def _is_valid_temperature(value: Any) -> bool:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return False
    try:
        return math.isfinite(value) and 0 < value <= MAX_CALIBRATION_TEMPERATURE
    except OverflowError:  # an int too large for a float
        return False


def _validate_calibration(calibration: Any) -> list[str]:
    if not isinstance(calibration, dict):
        return ["calibration must be a mapping or null."]
    errors: list[str] = []
    method = calibration.get("method")
    if method not in CALIBRATION_METHODS:
        errors.append(f"calibration.method must be one of {list(CALIBRATION_METHODS)}.")
    elif method == "temperature":
        temperature = calibration.get("temperature")
        if not _is_valid_temperature(temperature):
            errors.append(
                f"calibration.temperature must be a finite number with 0 < T <= {MAX_CALIBRATION_TEMPERATURE:g}."
            )
    fitted_on = calibration.get("fitted_on")
    if not (isinstance(fitted_on, str) and fitted_on):
        errors.append("calibration.fitted_on must be a non-empty string.")
    elif "test" in fitted_on.lower():
        errors.append("calibration.fitted_on must not name a test set (T is never fitted on test data).")
    return errors


def _encoder_license(encoder_id: Any) -> str | None:
    """Licence of a registered encoder, or None for unknown ids (the registry is torch-free)."""
    from wsi_ai.features.encoder_specs import ENCODER_SPECS

    spec = ENCODER_SPECS.get(encoder_id) if isinstance(encoder_id, str) else None
    return spec.license if spec is not None else None


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()
