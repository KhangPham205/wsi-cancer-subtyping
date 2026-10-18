"""Table-5 ablation of the AGDPF-WSI fusion model on the frozen site-preserved CV split (FUS-03; D-02, D-26..D-30, D-45).

This first slice holds the config loader, the per-variant materialisation onto the Phase 7 loaders, the D-02
preflight checklist with the shared exit and reason codes, and the dry-run unit plan. Every real stage runs the
preflight first; the stages themselves (``cv``, ``analyze``, ``sensitivity``, ``refit``, ``freeze``, ``all``) and
``--estimate`` are added by plans 09-19..09-22 and exit 2 until then. Nothing here trains, opens CUDA or reads a
held-out slide.

Run::

    python experiments/run_ablation.py --config experiments/configs/ablation_table5.yaml --preflight
    python experiments/run_ablation.py --config experiments/configs/ablation_table5.yaml --dry-run
    python experiments/run_ablation.py --config experiments/configs/ablation_table5.yaml --preflight --stage refit

The ablation config (schema ``ablation-config/1.0``, ``run_kind: ablation``) is NOT a CV config. Each variant is
materialised into a ``run_kind: cv`` dict (:func:`materialise_variant_config`) whose ``model`` block equals the
paper defaults (so the Phase 7 recipe check passes), whose dual-path knobs live under a separate ``dual_path`` key and
whose ``training`` block is byte-equal across variants (D-30). The Phase 7 loaders are then called with
``cfg_path`` = the tracked ablation config and ``cfg_bytes`` = :func:`variant_bytes` of the variant dict, so file
references resolve against the tracked file and the git-clean check sees a committed file (DR-01, DR-02).

The preflight prints ONE JSON checklist (stdout, exit 0) for D-02 (a)-(j) with absolute resolved paths, or fails on
the first failing item with one JSON line on stderr ``{error, reason, message}`` and the 07 D-05 exit code:

====  ==============================================================================================================
exit  reason codes (D-45; Phase 7 paths keep their own strings under the same exit numbers)
====  ==============================================================================================================
0     PASS
2     ``config_invalid``, ``protocol_uncommitted``, ``run_dir_outside_runs`` (also ``encoder_unavailable``,
      ``training_recipe_mismatch``)
3     ``split_sha_mismatch``, ``split_config_mismatch``, ``test_set_sha_mismatch``, ``pin_sha_mismatch``,
      ``protocol_sha_mismatch``, ``amendment_failed``, ``legacy_lock_key`` (also ``reference_run_mismatch``,
      ``sensitivity_variants_mismatch``)
4     ``test_lock_count_nonzero``
5     ``gpu_busy`` (stages, 09-19)
6     ``missing_features``, ``misaligned_features``
====  ==============================================================================================================

The held-out lock is read ONLY under its test-set key (``test_set_sha256``, D-42): a lock file named after the
split-file sha is a legacy key and exits 3 without its count ever being read.
"""

from __future__ import annotations

import argparse
import copy
import dataclasses
import hashlib
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import cv_common
import yaml
from cv_common import (
    EXIT_CONFIG,
    EXIT_INTEGRITY,
    EXIT_MISSING_FEATURES,
    EXIT_OK,
    EXIT_TEST_REFUSED,
    CliError,
)
from wsi_ai.datasets.cohort_batch import COHORT_FEATURES_FILE, load_cohort_features
from wsi_ai.evaluation.run_manifest import RunManifestError, load_run_manifest
from wsi_ai.features.encoder_specs import (
    UnknownEncoderError,
    encoder_availability,
    get_encoder_spec,
)
from wsi_ai.features.feature_store import list_feature_caches
from wsi_ai.inference import results as inference_results
from wsi_ai.models.checkpoint import (
    DUAL_PATH_BRANCH_ROLES,
    DUAL_PATH_FUSIONS,
    MODEL_ID_PATTERN,
    PROVENANCE_SYNTHETIC,
    PROVENANCE_TRAINED,
    CheckpointError,
    cross_part_problems,
    load_checkpoint,
)
from wsi_ai.runtime.paths import (
    PathConfigError,
    RunDirError,
    experiments_runs_dir,
    models_dir,
    processed_dir,
    resolve_run_dir,
    resolved_paths_summary,
    splits_dir,
)
from wsi_ai.training.runner import unit_seed

ABLATION_SCHEMA = "ablation-config/1.0"
PREFLIGHT_SCHEMA = "ablation-preflight/1.0"
DRY_RUN_SCHEMA = "ablation-dry-run/1.0"
VARIANT_IDS = ("V0", "V1", "V2", "V3", "V4", "V5", "V6")
STAGES = ("cv", "analyze", "sensitivity", "refit", "freeze", "all")
STAGES_NEEDING_PIPELINE_1_1 = ("refit", "freeze", "all")  # all = cv -> analyze -> sensitivity -> refit (D-28)
REQUIRED_PIPELINE_VERSION = "1.1.0"
BRANCH_KEYS = ("resnet", "cnn", "transformer")  # ablation encoder keys; V0 uses resnet, V1-V5 cnn and/or transformer
DUAL_PATH_KEYS = ("input_norm", "align_dim", "align_activation", "align_dropout", "ca_reduction", "ca_gate")
VARIANT_KEYS = frozenset({"source", "table_row", "architecture", "branches", "fusion", "refit_model_id", "enabled"})
SENSITIVITY_VARIANTS_KEY = "variants"
SCHEMES = ("primary", "sensitivity")
_REQUIRED_TOP_KEYS = (
    "task_config", "data_dir", "processed_dir", "output_dir", "encoder_weights_dir", "training_defaults",
    "cohort_extractions", "cv", "eval_protocol", "eval_protocol_sha256", "shared_hparams", "shared_hparams_sha256",
    "provenance", "test_policy", "missing_features", "patch_extraction", "training", "model_common",
    "dual_path_common", "encoders", "variants", "sensitivity", "reference_runs", "v0_reference", "budget",
)
_PATH_KEYS = (
    "task_config", "data_dir", "processed_dir", "output_dir", "encoder_weights_dir", "training_defaults",
    "cohort_extractions", "eval_protocol", "shared_hparams",
)
_SHA_CHARS = frozenset("0123456789abcdef")


# --------------------------------------------------------------------------- errors
def _fail(code: int, reason: str, message: str, **extra: Any) -> CliError:
    """A tabled failure with the D-45 stderr shape ``{error, reason, message}`` (plus ``exit_code`` and context)."""
    return CliError(
        code, message, {"error": reason, "reason": reason, "message": message, "exit_code": code, **extra}
    )


def _is_sha(value: Any) -> bool:
    return isinstance(value, str) and len(value) == 64 and set(value) <= _SHA_CHARS


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# --------------------------------------------------------------------------- config
def _mapping(cfg: dict[str, Any], key: str) -> dict[str, Any]:
    value = cfg.get(key)
    if not isinstance(value, dict):
        raise _fail(EXIT_CONFIG, "config_invalid", f"The ablation config key '{key}' must be a mapping.")
    return value


def _validate_variants(variants: dict[str, Any]) -> None:
    unknown = sorted(set(variants) - set(VARIANT_IDS))
    missing = [v for v in VARIANT_IDS if v not in variants]
    if unknown or missing:
        raise _fail(
            EXIT_CONFIG, "config_invalid", f"variants must be exactly {list(VARIANT_IDS)} (unknown {unknown}, missing {missing})."
        )
    for name in VARIANT_IDS:
        spec = variants[name]
        if not isinstance(spec, dict):
            raise _fail(EXIT_CONFIG, "config_invalid", f"variants.{name} must be a mapping.")
        bad = sorted(set(spec) - VARIANT_KEYS)
        if bad:
            raise _fail(EXIT_CONFIG, "config_invalid", f"variants.{name} has unknown keys {bad} (D-27 limits overrides).")
        if "enabled" in spec and not isinstance(spec["enabled"], bool):
            raise _fail(EXIT_CONFIG, "config_invalid", f"variants.{name}.enabled must be a boolean.")
    if variants["V6"] != {"enabled": False}:
        raise _fail(EXIT_CONFIG, "config_invalid", "variants.V6 (late fusion) must be {enabled: false} (D-10).")
    for name in VARIANT_IDS[:-1]:
        spec = variants[name]
        if spec.get("enabled", True) is False:
            continue
        for key in ("architecture", "branches", "fusion", "refit_model_id"):
            if key not in spec:
                raise _fail(EXIT_CONFIG, "config_invalid", f"variants.{name} needs '{key}'.")
        branches, fusion = spec["branches"], spec["fusion"]
        if not isinstance(branches, list) or not branches or any(b not in BRANCH_KEYS for b in branches):
            raise _fail(EXIT_CONFIG, "config_invalid", f"variants.{name}.branches must be a list of {list(BRANCH_KEYS)}.")
        if len(set(branches)) != len(branches):
            raise _fail(EXIT_CONFIG, "config_invalid", f"variants.{name}.branches must be unique.")
        refit_id = spec["refit_model_id"]
        if not isinstance(refit_id, str) or MODEL_ID_PATTERN.fullmatch(refit_id) is None:
            raise _fail(EXIT_CONFIG, "config_invalid", f"variants.{name}.refit_model_id is not a valid model id.")
        if name == "V0":
            if spec.get("source") != "rerun":
                raise _fail(EXIT_CONFIG, "config_invalid", "variants.V0.source must be 'rerun' (import is a run-level override, D-40).")
            if spec["architecture"] != "abmil" or branches != ["resnet"] or fusion is not None:
                raise _fail(EXIT_CONFIG, "config_invalid", "variants.V0 must be abmil on the resnet branch with no fusion.")
            continue
        if "source" in spec:
            raise _fail(EXIT_CONFIG, "config_invalid", f"variants.{name}.source is only valid for V0.")
        if spec["architecture"] != "dual_path_abmil":
            raise _fail(EXIT_CONFIG, "config_invalid", f"variants.{name}.architecture must be dual_path_abmil.")
        order = [b for b in DUAL_PATH_BRANCH_ROLES if b in branches]
        if branches != order:
            raise _fail(EXIT_CONFIG, "config_invalid", f"variants.{name}.branches must be a role-ordered subset of {list(DUAL_PATH_BRANCH_ROLES)}.")
        if fusion not in DUAL_PATH_FUSIONS or fusion == "late_channel_attention":
            raise _fail(EXIT_CONFIG, "config_invalid", f"variants.{name}.fusion {fusion!r} is not an enabled fusion.")
        if len(branches) == 1 and fusion != "concat":
            raise _fail(EXIT_CONFIG, "config_invalid", f"variants.{name}: a single branch needs fusion concat.")


def load_ablation_config(path: Path | str) -> dict[str, Any]:
    """Parse and validate an ``ablation-config/1.0`` file (schema, keys, types); anything wrong exits 2 ``config_invalid``."""
    target = Path(path)
    try:
        cfg = yaml.safe_load(target.read_bytes())
    except OSError:
        raise _fail(EXIT_CONFIG, "config_invalid", "The ablation config file cannot be read.") from None
    except yaml.YAMLError:
        raise _fail(EXIT_CONFIG, "config_invalid", "The ablation config file is not valid YAML.") from None
    if not isinstance(cfg, dict):
        raise _fail(EXIT_CONFIG, "config_invalid", "The ablation config must be a mapping.")
    if cfg.get("schema") != ABLATION_SCHEMA:
        raise _fail(EXIT_CONFIG, "config_invalid", f"schema must be {ABLATION_SCHEMA}.")
    if cfg.get("run_kind") != "ablation":
        raise _fail(EXIT_CONFIG, "config_invalid", "run_kind must be 'ablation'.")
    missing = [k for k in _REQUIRED_TOP_KEYS if k not in cfg]
    if missing:
        raise _fail(EXIT_CONFIG, "config_invalid", f"The ablation config is missing {missing}.")
    for key in _PATH_KEYS:
        if not isinstance(cfg[key], str) or not cfg[key]:
            raise _fail(EXIT_CONFIG, "config_invalid", f"'{key}' must be a non-empty path string.")
    for key in ("eval_protocol_sha256", "shared_hparams_sha256"):
        if not _is_sha(cfg[key]):
            raise _fail(EXIT_CONFIG, "config_invalid", f"'{key}' must be a 64-hex sha256.")
    if cfg["provenance"] not in cv_common.PROVENANCES:
        raise _fail(
            EXIT_CONFIG, "config_invalid", f"provenance must be '{PROVENANCE_TRAINED}' or '{PROVENANCE_SYNTHETIC}'."
        )
    if cfg["test_policy"] not in cv_common.TEST_POLICIES:
        raise _fail(EXIT_CONFIG, "config_invalid", "test_policy must be 'locked' (07 D-03).")
    if cfg["missing_features"] != "error":
        raise _fail(EXIT_CONFIG, "config_invalid", "missing_features must be 'error' (skipping a slide breaks the pairing).")
    cv = _mapping(cfg, "cv")
    if not isinstance(cv.get("split_file"), str) or not _is_sha(cv.get("split_sha256")):
        raise _fail(EXIT_CONFIG, "config_invalid", "cv needs split_file and a pinned 64-hex split_sha256.")
    training = _mapping(cfg, "training")
    forbidden = sorted({"learning_rate", "device"} & set(training))
    if forbidden:
        raise _fail(
            EXIT_CONFIG, "config_invalid",
            f"training must not set {forbidden}: the learning rate comes from the protocol, the device is a run-level override.",
        )
    _mapping(cfg, "patch_extraction")
    _mapping(cfg, "model_common")
    dual = _mapping(cfg, "dual_path_common")
    stray = sorted(set(dual) - set(DUAL_PATH_KEYS))
    if stray:
        raise _fail(EXIT_CONFIG, "config_invalid", f"dual_path_common has keys {stray}; only {list(DUAL_PATH_KEYS)} are common.")
    encoders = _mapping(cfg, "encoders")
    if set(encoders) != set(BRANCH_KEYS) or any(not isinstance(v, str) or not v for v in encoders.values()):
        raise _fail(EXIT_CONFIG, "config_invalid", f"encoders must map exactly {list(BRANCH_KEYS)} to encoder ids.")
    _validate_variants(_mapping(cfg, "variants"))
    grouped = _mapping(_mapping(cfg, "sensitivity"), "patient_grouped")
    enabled = [v for v in VARIANT_IDS if cfg["variants"][v].get("enabled", True) is not False]
    sens_variants = grouped.get("variants")
    if (
        not isinstance(sens_variants, list) or not sens_variants
        or any(v not in enabled for v in sens_variants) or len(set(sens_variants)) != len(sens_variants)
    ):
        raise _fail(EXIT_CONFIG, "config_invalid", "sensitivity.patient_grouped.variants must list enabled variants.")
    if not isinstance(grouped.get("split_file"), str) or not grouped["split_file"]:
        raise _fail(EXIT_CONFIG, "config_invalid", "sensitivity.patient_grouped.split_file must be a path string.")
    if grouped.get("split_sha256") is not None and not _is_sha(grouped["split_sha256"]):
        raise _fail(EXIT_CONFIG, "config_invalid", "sensitivity.patient_grouped.split_sha256 must be null or a 64-hex sha256.")
    if not isinstance(_mapping(cfg, "reference_runs").get("v0_cv"), str):
        raise _fail(EXIT_CONFIG, "config_invalid", "reference_runs.v0_cv must be a path string.")
    model_id = _mapping(cfg, "v0_reference").get("model_id")
    if not isinstance(model_id, str) or MODEL_ID_PATTERN.fullmatch(model_id) is None:
        raise _fail(EXIT_CONFIG, "config_invalid", "v0_reference.model_id must be a valid model id.")
    hours = _mapping(cfg, "budget").get("max_projected_hours")
    if isinstance(hours, bool) or not isinstance(hours, (int, float)) or not hours > 0:
        raise _fail(EXIT_CONFIG, "config_invalid", "budget.max_projected_hours must be a positive number.")
    if not isinstance(cfg.get("lease", {}), dict):
        raise _fail(EXIT_CONFIG, "config_invalid", "The 'lease' block must be a mapping.")
    return cfg


def enabled_variants(abl_cfg: dict[str, Any]) -> list[str]:
    """The variants a run materialises, in V0..V5 order (V6 is disabled, D-10)."""
    return [v for v in VARIANT_IDS if abl_cfg["variants"][v].get("enabled", True) is not False]


def sensitivity_variants(abl_cfg: dict[str, Any]) -> list[str]:
    return list(abl_cfg["sensitivity"]["patient_grouped"]["variants"])


def check_sensitivity_variants(abl_cfg: dict[str, Any], protocol: dict[str, Any]) -> None:
    """``sensitivity.patient_grouped.variants`` must equal the frozen protocol's ``cv.sensitivity.variants`` (exit 3)."""
    cv = protocol.get("cv") if isinstance(protocol.get("cv"), dict) else {}
    overlay = cv.get("sensitivity") if isinstance(cv.get("sensitivity"), dict) else {}
    wanted = overlay.get("variants")
    if not isinstance(wanted, list) or sensitivity_variants(abl_cfg) != wanted:
        raise _fail(
            EXIT_INTEGRITY, "sensitivity_variants_mismatch",
            "sensitivity.patient_grouped.variants differ from the protocol's cv.sensitivity.variants.",
        )


# --------------------------------------------------------------------------- materialisation (DR-01, DR-02)
def materialise_variant_config(
    abl_cfg: dict[str, Any], variant: str, *, device: str, scheme: str = "primary"
) -> dict[str, Any]:
    """The ``run_kind: cv`` dict of one variant, ready for the Phase 7 loaders.

    * ``model`` equals ``model_common`` (== the paper defaults model, so the recipe check passes); the dual-path knobs
      sit under a separate ``dual_path`` key ``{**dual_path_common, fusion, fusion_scope, branch_roles}``.
    * ``features`` is the legacy ``encoder_id`` form for V0 and ``features.encoders [{role, encoder_id,
      encoder_weights_dir}]`` in role order for V1-V5.
    * ``training`` is the shared block plus the run-level ``device``; it is byte-equal across variants (D-30).
    * ``scheme`` ``primary`` pins the site-grouped split (``refit_model_id`` = the D-26 id); ``sensitivity`` pins the
      patient-grouped split with ``cv.role sensitivity`` and the primary sha, prefix ``..._sens_<v>`` and no refit id.

    File references stay relative to the tracked ablation config; V6 is never materialised.
    """
    if scheme not in SCHEMES:
        raise _fail(EXIT_CONFIG, "config_invalid", f"scheme must be one of {list(SCHEMES)}.")
    if variant not in abl_cfg["variants"] or abl_cfg["variants"][variant].get("enabled", True) is False:
        raise _fail(EXIT_CONFIG, "config_invalid", f"Variant {variant!r} is not enabled; it is not materialised.")
    if not isinstance(device, str) or not device:
        raise _fail(EXIT_CONFIG, "config_invalid", "device must be a non-empty string.")
    spec = abl_cfg["variants"][variant]
    weights_dir = abl_cfg["encoder_weights_dir"]
    patch = copy.deepcopy(abl_cfg["patch_extraction"])
    if spec["architecture"] == "abmil":
        features: dict[str, Any] = {
            "encoder_id": abl_cfg["encoders"]["resnet"], "encoder_weights_dir": weights_dir, "patch_extraction": patch,
        }
    else:
        features = {
            "encoders": [
                {"role": role, "encoder_id": abl_cfg["encoders"][role], "encoder_weights_dir": weights_dir}
                for role in spec["branches"]
            ],
            "patch_extraction": patch,
        }
    cv_block: dict[str, Any] = {"split_file": abl_cfg["cv"]["split_file"], "split_sha256": abl_cfg["cv"]["split_sha256"]}
    prefix = f"tcga_nsclc_ablation_{variant.lower()}"
    if scheme == "sensitivity":
        if variant not in sensitivity_variants(abl_cfg):
            raise _fail(EXIT_CONFIG, "config_invalid", f"Variant {variant!r} is not a sensitivity variant.")
        grouped = abl_cfg["sensitivity"]["patient_grouped"]
        cv_block = {
            "split_file": grouped["split_file"], "split_sha256": grouped["split_sha256"], "role": "sensitivity",
            "primary_split_sha256": abl_cfg["cv"]["split_sha256"],
        }
        prefix = f"tcga_nsclc_ablation_sens_{variant.lower()}"
    cfg: dict[str, Any] = {
        "run_kind": "cv",
        "variant": variant,
        "architecture": spec["architecture"],
        "provenance": abl_cfg["provenance"],
        "test_policy": "locked",
        "task_config": abl_cfg["task_config"],
        "eval_protocol": abl_cfg["eval_protocol"],
        "training_defaults": abl_cfg["training_defaults"],
        "shared_hparams": abl_cfg["shared_hparams"],
        "cohort_extractions": abl_cfg["cohort_extractions"],
        "cv": cv_block,
        "model_id_prefix": prefix,
        "features": features,
        "missing_features": "error",
        "model": copy.deepcopy(abl_cfg["model_common"]),
        "training": {**copy.deepcopy(abl_cfg["training"]), "device": device},
        "lease": copy.deepcopy(abl_cfg.get("lease", {})),
    }
    if scheme == "primary":
        cfg["refit_model_id"] = spec["refit_model_id"]
    if spec["architecture"] == "dual_path_abmil":
        cfg["dual_path"] = {
            **copy.deepcopy(abl_cfg["dual_path_common"]),
            "fusion": spec["fusion"],
            "fusion_scope": "bag" if spec["fusion"] == "late_channel_attention" else "instance",
            "branch_roles": list(spec["branches"]),
        }
    cv_common.encoder_entries(features)  # structural check of the features block (exit 2)
    return cfg


def variant_bytes(cfg: dict[str, Any]) -> bytes:
    """The canonical bytes of a materialised variant (``yaml.safe_dump`` with sorted keys), the ``cfg_bytes`` of the loaders.

    ``training.device`` is left out: it is a run-level override (D-29) and must change neither the config sha nor
    the run id. Everything else in the dict is part of the bytes.
    """
    canonical = copy.deepcopy(cfg)
    canonical["training"].pop("device", None)
    return yaml.safe_dump(canonical, sort_keys=True).encode("utf-8")


# --------------------------------------------------------------------------- preflight helpers
def _resolve(cfg_path: Path, value: str) -> Path:
    return cv_common.resolve_ref(cfg_path, value)


def _reason_for_prereg(exc: CliError) -> CliError:
    """Phase 7 ``check_preregistration`` failures under the D-45 reason codes (the exit number is kept)."""
    message = str(exc)
    low = message.lower()
    if exc.code == EXIT_CONFIG:
        reason = "protocol_uncommitted" if "tracked by git" in low else "config_invalid"
    elif "sensitivity" in low and ("overlay" in low or "config" in low or "purpose" in low) or "cv block" in low or "config of the frozen split" in low:
        reason = "split_config_mismatch"
    elif "shared hparams" in low:
        reason = "pin_sha_mismatch"
    elif "training_defaults" in low or "training defaults" in low or "another task" in low:
        reason = "protocol_sha_mismatch"
    else:
        reason = "amendment_failed"
    return _fail(exc.code, reason, message)


def _reason_for_inputs(exc: CliError) -> CliError:
    """Phase 7 ``load_cv_inputs`` failures under the D-45 reason codes."""
    message = str(exc)
    if exc.code == EXIT_CONFIG:
        return _fail(EXIT_CONFIG, "config_invalid", message)
    low = message.lower()
    reason = "pin_sha_mismatch" if ("registry" in low or "pins" in low or "extraction pin" in low) else "split_sha_mismatch"
    return _fail(exc.code, reason, message)


def _item(items: list[dict[str, Any]], item_id: str, name: str, detail: Any = None, *, status: str = "PASS") -> None:
    items.append({"id": item_id, "name": name, "status": status, **({} if detail is None else {"detail": detail})})


def _v2_protocol_sha(protocol: dict[str, Any], protocol_sha: str) -> str | None:
    """The v2 file sha the shared-hparams file names: the file itself for v2, the ``from_version 2`` record for v3."""
    version = protocol.get("protocol_version")
    if version == 2:
        return protocol_sha
    amendments = protocol.get("amendments") if isinstance(protocol.get("amendments"), list) else []
    shas = [a.get("from_sha256") for a in amendments if isinstance(a, dict) and a.get("from_version") == 2]
    return shas[0] if len(shas) == 1 and _is_sha(shas[0]) else None


def _check_paths(abl_cfg: dict[str, Any], cfg_path: Path) -> dict[str, Path]:
    """Resolve every path from the config file; ``output_dir`` and ``processed_dir`` must be the configured runtime dirs."""
    out = {key: _resolve(cfg_path, abl_cfg[key]) for key in _PATH_KEYS}
    if out["output_dir"].resolve() != experiments_runs_dir().resolve():
        raise _fail(
            EXIT_CONFIG, "run_dir_outside_runs", "output_dir does not resolve to the experiments runs directory."
        )
    if out["processed_dir"].resolve() != processed_dir().resolve():
        raise _fail(EXIT_CONFIG, "config_invalid", "processed_dir does not resolve to the processed-data directory.")
    out["cv_split"] = _resolve(cfg_path, abl_cfg["cv"]["split_file"])
    out["patient_split"] = _resolve(cfg_path, abl_cfg["sensitivity"]["patient_grouped"]["split_file"])
    out["reference_run"] = _resolve(cfg_path, abl_cfg["reference_runs"]["v0_cv"])
    return out


def _check_git(abl_cfg: dict[str, Any], cfg_path: Path, paths: dict[str, Path], items: list[dict[str, Any]]) -> str:
    """(a) the protocol, shared-hparams and ablation config files are tracked and clean, for trained provenance only."""
    if abl_cfg["provenance"] != PROVENANCE_TRAINED:
        _item(items, "a", "protocol_git_check", "skipped_synthetic", status="skipped_synthetic")
        return "skipped_synthetic"
    files = (("protocol", paths["eval_protocol"]), ("shared_hparams", paths["shared_hparams"]), ("ablation_config", cfg_path))
    dirty = [name for name, path in files if not cv_common.git_tracked_and_clean(path)]
    if dirty:
        raise _fail(
            EXIT_CONFIG, "protocol_uncommitted", f"Not tracked by git or modified since the last commit: {dirty}.",
            files=dirty,
        )
    _item(items, "a", "protocol_git_check", [name for name, _ in files])
    return "passed"


def _check_protocol(
    abl_cfg: dict[str, Any], paths: dict[str, Path], items: list[dict[str, Any]]
) -> tuple[dict[str, Any], str]:
    """(a) the frozen protocol: sha pin, required keys, ``deployed_variant``, a set learning rate."""
    try:
        protocol = cv_common.load_frozen_protocol(paths["eval_protocol"])
    except CliError as exc:
        raise _fail(EXIT_CONFIG, "config_invalid", str(exc)) from None
    protocol_sha = _sha256(paths["eval_protocol"])
    if protocol_sha != abl_cfg["eval_protocol_sha256"]:
        raise _fail(
            EXIT_INTEGRITY, "protocol_sha_mismatch", "The evaluation protocol differs from the config's eval_protocol_sha256."
        )
    if protocol.get("deployed_variant") not in enabled_variants(abl_cfg) or protocol.get("deployed_variant") == "V0":
        raise _fail(EXIT_CONFIG, "config_invalid", "The protocol's deployed_variant is not an enabled dual-path variant.")
    shared = protocol.get("shared_hparams") if isinstance(protocol.get("shared_hparams"), dict) else {}
    lr = shared.get("learning_rate")
    if isinstance(lr, bool) or not isinstance(lr, (int, float)) or not lr > 0:
        raise _fail(EXIT_CONFIG, "config_invalid", "The protocol's shared_hparams.learning_rate is not set.")
    _item(
        items, "a", "protocol",
        {"protocol_version": protocol["protocol_version"], "sha256": protocol_sha,
         "deployed_variant": protocol["deployed_variant"], "primary_metric": protocol["primary_metric"]},
    )
    return protocol, protocol_sha


def _check_shared(
    abl_cfg: dict[str, Any], paths: dict[str, Path], protocol: dict[str, Any], protocol_sha: str, lr: float,
    items: list[dict[str, Any]],
) -> None:
    """(c) the derived shared-hparams file: pinned sha, the protocol's learning rate, the v2 sha it was derived from."""
    if not paths["shared_hparams"].is_file():
        raise _fail(EXIT_CONFIG, "config_invalid", "The shared-hparams file does not exist.")
    if _sha256(paths["shared_hparams"]) != abl_cfg["shared_hparams_sha256"]:
        raise _fail(
            EXIT_INTEGRITY, "pin_sha_mismatch", "The shared-hparams file differs from the config's shared_hparams_sha256."
        )
    try:
        shared = yaml.safe_load(paths["shared_hparams"].read_bytes())
    except yaml.YAMLError:
        raise _fail(EXIT_INTEGRITY, "pin_sha_mismatch", "The shared-hparams file is not valid YAML.") from None
    shared = shared if isinstance(shared, dict) else {}
    if shared.get("learning_rate") != lr:
        raise _fail(
            EXIT_INTEGRITY, "pin_sha_mismatch", "The shared-hparams learning_rate differs from the protocol's (never retuned)."
        )
    v2_sha = _v2_protocol_sha(protocol, protocol_sha)
    if v2_sha is None or shared.get("eval_protocol_sha256") != v2_sha:
        raise _fail(
            EXIT_INTEGRITY, "pin_sha_mismatch", "The shared-hparams eval_protocol_sha256 is not the v2 protocol sha."
        )
    _item(items, "c", "shared_hparams", {"learning_rate": lr, "eval_protocol_sha256": v2_sha})


def _check_reference_run(
    abl_cfg: dict[str, Any], paths: dict[str, Path], inputs: cv_common.CVInputs, protocol: dict[str, Any],
    protocol_sha: str, lr: float, items: list[dict[str, Any]],
) -> None:
    """(d) the Phase 7 V0 CV run used this split, the v2 protocol and lr, and the same training and model recipe."""
    try:
        run_dir = resolve_run_dir(str(paths["reference_run"]))
    except RunDirError:
        raise _fail(
            EXIT_CONFIG, "run_dir_outside_runs", "reference_runs.v0_cv is not a direct child of the experiments runs directory."
        ) from None
    except PathConfigError as exc:
        raise _fail(EXIT_CONFIG, "config_invalid", str(exc)) from None
    try:
        manifest = load_run_manifest(run_dir)
    except RunManifestError as exc:
        raise _fail(EXIT_CONFIG, "config_invalid", f"The reference V0 CV run is not usable: {exc}") from None
    run_inputs = manifest.get("inputs") if isinstance(manifest.get("inputs"), dict) else {}
    run_split = (run_inputs.get("cv_split") or {}).get("sha256")
    run_protocol = (run_inputs.get("eval_protocol") or {}).get("sha256")
    if manifest.get("kind") != cv_common.CV_MANIFEST_KIND or manifest.get("status") != "completed":
        raise _fail(EXIT_CONFIG, "config_invalid", "reference_runs.v0_cv is not a completed cv_v0 run.")
    if run_split != inputs.split_sha256 or run_protocol != _v2_protocol_sha(protocol, protocol_sha):
        raise _fail(
            EXIT_INTEGRITY, "reference_run_mismatch",
            "The reference V0 CV run used another split file or protocol than the ablation config pins.",
        )
    if manifest.get("learning_rate") != lr:
        raise _fail(EXIT_INTEGRITY, "reference_run_mismatch", "The reference V0 CV run used another learning rate.")
    try:
        ref_cfg = yaml.safe_load((run_dir / "config.yaml").read_bytes())
    except (OSError, yaml.YAMLError):
        raise _fail(EXIT_CONFIG, "config_invalid", "The reference V0 CV run has no readable config copy.") from None
    ref_cfg = ref_cfg if isinstance(ref_cfg, dict) else {}
    ref_training = {k: v for k, v in (ref_cfg.get("training") or {}).items() if k != "device"}
    if ref_training != abl_cfg["training"] or (ref_cfg.get("model") or {}) != abl_cfg["model_common"]:
        raise _fail(
            EXIT_CONFIG, "training_recipe_mismatch",
            "The ablation training/model blocks differ from the reference V0 CV run's config copy (device excluded).",
        )
    _item(items, "d", "training_recipe", {"reference_run": manifest.get("run_id"), "equals_reference_v0": True})


def _check_lock(inputs: cv_common.CVInputs, items: list[dict[str, Any]]) -> dict[str, Any]:
    """(h) the held-out lock, read only under ``test_set_sha256``; a legacy split-sha key exits 3, a count != 0 exits 4."""
    try:
        cv_common.check_no_legacy_lock(inputs)
        lock = cv_common.read_lock(inputs)
    except CliError as exc:
        legacy = isinstance(exc.payload, dict) and exc.payload.get("error") == "legacy_lock_key"
        reason = "legacy_lock_key" if legacy else ("test_set_sha_mismatch" if exc.code == EXIT_INTEGRITY else "config_invalid")
        raise _fail(exc.code, reason, str(exc)) from None
    if lock["access_count"] != 0:
        raise _fail(
            EXIT_TEST_REFUSED, "test_lock_count_nonzero",
            f"The held-out test set has been accessed {lock['access_count']} time(s); the ablation needs 0.",
            lock_file_rel=lock["lock_file_rel"], access_count=lock["access_count"],
        )
    _item(items, "h", "test_lock", {**lock, "key": "test_set_sha256"})
    return lock


def _check_encoders(
    abl_cfg: dict[str, Any], paths: dict[str, Path], items: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """(f) all three encoders: licence text always, availability + sha + accepted licence for trained provenance."""
    synthetic = abl_cfg["provenance"] == PROVENANCE_SYNTHETIC
    rows: list[dict[str, Any]] = []
    for role in BRANCH_KEYS:
        encoder_id = abl_cfg["encoders"][role]
        try:
            spec = get_encoder_spec(encoder_id)
        except UnknownEncoderError:
            raise _fail(EXIT_CONFIG, "config_invalid", f"Unknown encoder '{encoder_id}'.") from None
        row: dict[str, Any] = {"role": role, "encoder_id": encoder_id, "license": spec.license}
        if synthetic:
            row["status"] = "skipped_synthetic"
        else:
            avail = encoder_availability(spec, paths["encoder_weights_dir"])
            if not avail["available"]:
                raise _fail(EXIT_CONFIG, "encoder_unavailable", f"Encoder weights unavailable: {avail['reason']}")
            row.update({"status": "available", "weights_sha256": avail["weights_sha256"],
                        "license_accepted": avail["license_accepted"]})
        rows.append(row)
    _item(items, "f", "encoders", rows, status="skipped_synthetic" if synthetic else "PASS")
    return rows


def _check_coverage(
    abl_cfg: dict[str, Any], cfg_path: Path, inputs: cv_common.CVInputs, items: list[dict[str, Any]]
) -> dict[str, Any]:
    """(e) every DEVELOPMENT slide has all three encoders on its pinned extraction (registry and on-disk caches).

    A missing registry row or cache is ``missing_features``; a registry status ``misaligned``, a row or cache on another
    extraction, or parts whose identities disagree is ``misaligned_features`` (both exit 6, counts only in the message).
    Held-out rows are never inspected.
    """
    path = splits_dir() / inputs.task.task_id / COHORT_FEATURES_FILE
    try:
        registry, registry_sha = load_cohort_features(path)
    except FileNotFoundError:
        raise _fail(
            EXIT_CONFIG, "config_invalid", "The cohort coverage registry does not exist; run prepare_features.py --verify-only first."
        ) from None
    except (OSError, ValueError) as exc:
        raise _fail(EXIT_INTEGRITY, "pin_sha_mismatch", f"The cohort coverage registry is not usable: {exc}") from None
    if registry.get("cohort_extractions_sha256") != inputs.registry_sha256:
        raise _fail(EXIT_INTEGRITY, "pin_sha_mismatch", "The coverage registry was built against another extraction registry.")
    slides = registry.get("slides")
    if not isinstance(slides, list):
        raise _fail(EXIT_INTEGRITY, "pin_sha_mismatch", "The cohort coverage registry has no slide rows.")
    dev = set(inputs.dev_ids)
    rows = {r["slide_id"]: r for r in slides if isinstance(r, dict) and r.get("slide_id") in dev}
    encoder_ids = [abl_cfg["encoders"][role] for role in BRANCH_KEYS]
    n_missing = n_misaligned = 0
    for sid in inputs.dev_ids:
        row = rows.get(sid)
        ids = row.get("feature_ids") if row is not None else None
        if row is None or row.get("status") == "missing":
            n_missing += 1
        elif row.get("status") != "ok" or row.get("extraction_id") != inputs.pins.get(sid):
            n_misaligned += 1
        elif not isinstance(ids, dict) or any(not ids.get(e) for e in encoder_ids):
            n_missing += 1

    all_encoders = {
        "encoders": [
            {"role": role, "encoder_id": abl_cfg["encoders"][role], "encoder_weights_dir": abl_cfg["encoder_weights_dir"]}
            for role in BRANCH_KEYS
        ],
        "patch_extraction": abl_cfg["patch_extraction"],
    }
    shim = dataclasses.replace(inputs, cfg={**inputs.cfg, "features": all_encoders})
    try:
        selectors, _ = cv_common.build_selectors(shim)
    except CliError as exc:
        raise _fail(exc.code, "encoder_unavailable" if exc.code == EXIT_CONFIG else "config_invalid", str(exc)) from None
    processed = processed_dir()
    for sid in inputs.dev_ids:
        listed = list_feature_caches(processed, sid)
        on_pin = [m for m in listed if (m.get("identity") or {}).get("extraction_id") == inputs.pins.get(sid)]
        matched: list[dict[str, Any]] = []
        for selector in selectors:
            found = next((m for m in on_pin if selector.matches(m)), None)
            if found is not None:
                matched.append(found)
            elif any(selector.matches(m) for m in listed):
                n_misaligned += 1  # a cache of this encoder exists, but only on another extraction
            else:
                n_missing += 1
        if len(matched) == len(selectors) and cross_part_problems(matched):
            n_misaligned += 1
    if n_misaligned:
        raise _fail(
            EXIT_MISSING_FEATURES, "misaligned_features",
            f"{n_misaligned} development slide/encoder pair(s) are misaligned with their pinned extraction.",
            n_misaligned=n_misaligned, n_missing=n_missing,
        )
    if n_missing:
        raise _fail(
            EXIT_MISSING_FEATURES, "missing_features",
            f"{n_missing} development slide/encoder pair(s) have no feature cache on the pinned extraction.",
            n_missing=n_missing,
        )
    detail = {
        "n_dev_slides": len(inputs.dev_ids), "encoders": encoder_ids, "registry_sha256": registry_sha,
        "registry_cv_split_sha256": registry.get("cv_split_sha256"),
    }
    _item(items, "e", "feature_coverage", detail)
    return detail


def _check_v0_model(
    abl_cfg: dict[str, Any], items: list[dict[str, Any]]
) -> dict[str, Any]:
    """(g) the registered V0 loads with its weights sha verified; ``v0_reference`` records ``(model_id, weights_sha256)``."""
    model_id = abl_cfg["v0_reference"]["model_id"]
    allow_synthetic = abl_cfg["provenance"] == PROVENANCE_SYNTHETIC
    try:
        contract, _ = load_checkpoint(models_dir() / model_id, allow_synthetic=allow_synthetic)
    except (CheckpointError, OSError) as exc:
        raise _fail(EXIT_CONFIG, "config_invalid", f"The registered V0 model cannot be loaded: {exc}") from None
    if contract.architecture != "abmil":
        raise _fail(EXIT_CONFIG, "config_invalid", "The registered V0 model is not an abmil checkpoint.")
    reference = {"model_id": model_id, "weights_sha256": contract.weights_sha256}
    _item(items, "g", "v0_reference", reference)
    return reference


def _check_pipeline_version(stage: str, items: list[dict[str, Any]]) -> None:
    """(i) the refit and freeze stages need the single 1.1.0 pipeline bump (plan 09-02)."""
    version = inference_results.INFERENCE_PIPELINE_VERSION
    if stage in STAGES_NEEDING_PIPELINE_1_1:
        if version != REQUIRED_PIPELINE_VERSION:
            raise _fail(
                EXIT_CONFIG, "config_invalid",
                f"--stage {stage} needs INFERENCE_PIPELINE_VERSION {REQUIRED_PIPELINE_VERSION} (found {version}); plan 09-02 is not merged.",
            )
        _item(items, "i", "inference_pipeline_version", version)
    else:
        _item(items, "i", "inference_pipeline_version", f"not required for stage {stage}", status="not_applicable")


def _check_sensitivity(
    abl_cfg: dict[str, Any], cfg_path: Path, paths: dict[str, Path], protocol: dict[str, Any],
    inputs: cv_common.CVInputs, device: str, items: list[dict[str, Any]],
) -> cv_common.CVInputs:
    """(j) the patient-grouped split: pinned sha, sidecar, PATIENT_SENSITIVITY config, same dev set and held-out key."""
    grouped = abl_cfg["sensitivity"]["patient_grouped"]
    if grouped["split_sha256"] is None:
        raise _fail(
            EXIT_CONFIG, "config_invalid",
            "sensitivity.patient_grouped.split_sha256 is null; plan 09-23 pins it after the patient-grouped freeze.",
        )
    check_sensitivity_variants(abl_cfg, protocol)
    split_path = paths["patient_split"]
    if not split_path.is_file():
        raise _fail(EXIT_CONFIG, "config_invalid", "The patient-grouped split does not exist; freeze it first (09-13).")
    if _sha256(split_path) != grouped["split_sha256"]:
        raise _fail(
            EXIT_INTEGRITY, "split_sha_mismatch", "The patient-grouped split differs from sensitivity.patient_grouped.split_sha256."
        )
    cfg = materialise_variant_config(abl_cfg, "V0", device=device, scheme="sensitivity")
    try:
        sens = cv_common.load_cv_inputs(cfg, cfg_path, cfg_bytes=variant_bytes(cfg))
    except CliError as exc:
        raise _reason_for_inputs(exc) from None
    if sens.dev_ids != inputs.dev_ids or sens.split.test_set_sha256 != inputs.split.test_set_sha256:
        raise _fail(
            EXIT_INTEGRITY, "test_set_sha_mismatch",
            "The patient-grouped split has another development set or held-out set than the primary split.",
        )
    try:
        same_lock = cv_common.held_out_lock(sens).path == cv_common.held_out_lock(inputs).path
    except CliError as exc:
        raise _fail(exc.code, "test_set_sha_mismatch", str(exc)) from None
    if not same_lock:
        raise _fail(EXIT_INTEGRITY, "test_set_sha_mismatch", "The two splits resolve to different held-out lock keys.")
    try:
        cv_common.check_preregistration("cv", sens, cfg, cfg_path)
    except CliError as exc:
        raise _reason_for_prereg(exc) from None
    _item(
        items, "j", "patient_split",
        {"sha256": sens.split_sha256, "config": sens.split.config.grouping, "n_folds": sens.split.config.n_folds,
         "n_repeats": sens.split.config.n_repeats, "variants": sensitivity_variants(abl_cfg)},
    )
    return sens


# --------------------------------------------------------------------------- preflight
def _run_preflight(
    abl_cfg: dict[str, Any], cfg_path: Path | str, *, stage: str | None, device: str
) -> tuple[dict[str, Any], SimpleNamespace]:
    cfg_path = Path(cfg_path).resolve()
    stage = stage or "cv"
    if stage not in STAGES:
        raise _fail(EXIT_CONFIG, "config_invalid", f"--stage must be one of {list(STAGES)}.")
    items: list[dict[str, Any]] = []
    paths = _check_paths(abl_cfg, cfg_path)
    _item(items, "-", "config", {"schema": ABLATION_SCHEMA, "provenance": abl_cfg["provenance"], "test_policy": "locked"})
    git_check = _check_git(abl_cfg, cfg_path, paths, items)
    protocol, protocol_sha = _check_protocol(abl_cfg, paths, items)
    lr = float(protocol["shared_hparams"]["learning_rate"])
    _check_shared(abl_cfg, paths, protocol, protocol_sha, lr, items)

    if not paths["cv_split"].is_file():
        raise _fail(EXIT_CONFIG, "config_invalid", "The frozen CV split does not exist; run freeze_cv_split.py first.")
    if _sha256(paths["cv_split"]) != abl_cfg["cv"]["split_sha256"]:
        raise _fail(EXIT_INTEGRITY, "split_sha_mismatch", "The frozen split file differs from the config's cv.split_sha256.")
    v0_cfg = materialise_variant_config(abl_cfg, "V0", device=device)
    try:
        inputs = cv_common.load_cv_inputs(v0_cfg, cfg_path, cfg_bytes=variant_bytes(v0_cfg))
    except CliError as exc:
        raise _reason_for_inputs(exc) from None
    _item(
        items, "b", "split_sha256",
        {"sha256": inputs.split_sha256, "n_dev_slides": len(inputs.dev_ids), "n_heldout_slides": len(inputs.test_ids)},
    )
    try:
        mapped = cv_common.verify_cv_mapping(protocol, real=inputs.real, split_config=inputs.split.config)
    except CliError as exc:
        raise _fail(exc.code, "split_config_mismatch" if exc.code == EXIT_INTEGRITY else "config_invalid", str(exc)) from None
    _item(
        items, "b", "split_config",
        {"grouping": mapped.grouping, "n_folds": mapped.n_folds, "n_repeats": mapped.n_repeats,
         "equals_protocol_mapping": True},
    )
    try:
        cv_common.held_out_lock(inputs)
    except CliError as exc:
        raise _fail(exc.code, "test_set_sha_mismatch", str(exc)) from None
    _item(items, "b", "test_set_sha256", {"sha256": inputs.split.test_set_sha256, "recomputed": True})
    try:
        prereg = cv_common.check_preregistration("cv", inputs, v0_cfg, cfg_path)
    except CliError as exc:
        raise _reason_for_prereg(exc) from None
    _item(
        items, "a", "preregistration",
        {"protocol_version": prereg["protocol_version"], "amendment_chain": "verified", "training_defaults_sha256": prereg["training_defaults_sha256"]},
    )
    _check_reference_run(abl_cfg, paths, inputs, protocol, protocol_sha, lr, items)
    lock = _check_lock(inputs, items)
    _check_encoders(abl_cfg, paths, items)
    _check_coverage(abl_cfg, cfg_path, inputs, items)
    v0_reference = _check_v0_model(abl_cfg, items)
    _check_pipeline_version(stage, items)
    sens = _check_sensitivity(abl_cfg, cfg_path, paths, protocol, inputs, device, items)

    shown = {
        "config": cfg_path, "task_config": paths["task_config"], "eval_protocol": paths["eval_protocol"],
        "shared_hparams": paths["shared_hparams"], "cv_split": paths["cv_split"],
        "patient_split": paths["patient_split"], "cohort_extractions": paths["cohort_extractions"],
        "cohort_features": splits_dir() / inputs.task.task_id / COHORT_FEATURES_FILE,
        "training_defaults": paths["training_defaults"], "processed_dir": processed_dir(),
        "output_dir": paths["output_dir"], "models_dir": models_dir(), "reference_run": paths["reference_run"],
        "encoder_weights_dir": paths["encoder_weights_dir"], "data_dir": paths["data_dir"],
    }
    checklist = {
        "schema": PREFLIGHT_SCHEMA,
        "result": "PASS",
        "stage": stage,
        "honesty_level": inputs.honesty_level,
        "provenance": abl_cfg["provenance"],
        "protocol_git_check": git_check,
        "variants": enabled_variants(abl_cfg),
        "test_lock": lock,
        "v0_reference": v0_reference,
        "items": items,
        "resolved_paths": resolved_paths_summary(**shown),
    }
    return checklist, SimpleNamespace(inputs=inputs, sensitivity=sens, protocol=protocol)


def preflight(abl_cfg: dict[str, Any], cfg_path: Path | str, *, stage: str | None = "cv", device: str = "cpu") -> dict[str, Any]:
    """The D-02 checklist (a)-(j) of an ablation config; raises :class:`CliError` with the D-45 payload on the first failure."""
    return _run_preflight(abl_cfg, cfg_path, stage=stage, device=device)[0]


# --------------------------------------------------------------------------- unit plan (D-29)
def unit_plan(
    abl_cfg: dict[str, Any], inputs: cv_common.CVInputs, variants: list[str], *, scheme: str = "primary"
) -> list[dict[str, Any]]:
    """The CV units of ``variants`` in repeat -> fold -> variant order (D-29): a partial run still yields paired units.

    Every variant of one ``(repeat, fold)`` carries the same seed ``base + 100 * repeat + fold`` (read from the split and
    asserted, D-28) and the same slide lists, so only the model differs. Nothing is trained or written.
    """
    base = inputs.split.config.seed
    units: list[dict[str, Any]] = []
    for fold in inputs.split.folds:
        want = unit_seed(fold.repeat, fold.fold, base=base)
        if fold.unit_seed != want:
            raise _fail(EXIT_INTEGRITY, "split_config_mismatch", "A fold's unit seed differs from seed + 100 * repeat + fold.")
        for variant in variants:
            prefix = f"tcga_nsclc_ablation_{'sens_' if scheme == 'sensitivity' else ''}{variant.lower()}"
            units.append({
                "scheme": scheme,
                "variant": variant,
                "repeat": fold.repeat,
                "fold": fold.fold,
                "seed": fold.unit_seed,
                "n_train": len(fold.train),
                "n_inner": len(fold.inner_val),
                "n_val": len(fold.val),
                "model_id": f"{prefix}__r{fold.repeat}f{fold.fold}",
            })
    return units


def _select_variants(text: str | None, allowed: list[str]) -> list[str]:
    if text is None:
        return list(allowed)
    wanted = [part.strip() for part in text.split(",") if part.strip()]
    unknown = [v for v in wanted if v not in allowed]
    if not wanted or unknown or len(set(wanted)) != len(wanted):
        raise _fail(EXIT_CONFIG, "config_invalid", f"--variants must be a comma list of {allowed} (got {text!r}).")
    return [v for v in allowed if v in wanted]


# --------------------------------------------------------------------------- CLI
def _dry_run(abl_cfg: dict[str, Any], args: argparse.Namespace, cfg_path: Path) -> dict[str, Any]:
    checklist, ctx = _run_preflight(abl_cfg, cfg_path, stage=args.stage, device=args.device or "cpu")
    stage = args.stage or "cv"
    units: list[dict[str, Any]] = []
    selected = _select_variants(args.variants, enabled_variants(abl_cfg))
    if stage in ("cv", "all"):
        units += unit_plan(abl_cfg, ctx.inputs, selected)
    if stage in ("sensitivity", "all"):
        units += unit_plan(
            abl_cfg, ctx.sensitivity, [v for v in sensitivity_variants(abl_cfg) if v in selected], scheme="sensitivity"
        )
    return {
        "schema": DRY_RUN_SCHEMA,
        "stage": stage,
        "preflight": checklist["result"],
        "order": "repeat > fold > variant",
        "n_units": len(units),
        "units": units,
        "resolved_paths": checklist["resolved_paths"],
    }


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", required=True, type=Path, help="the tracked ablation-config/1.0 file")
    ap.add_argument("--preflight", action="store_true", help="print the D-02 PASS/FAIL checklist; never trains or opens CUDA")
    ap.add_argument("--estimate", action="store_true", help="device and runtime estimate (plan 09-19; not available yet)")
    ap.add_argument("--stage", choices=STAGES, default=None, help="stage to run or to preflight (stages: plans 09-19..09-22)")
    ap.add_argument("--variants", default=None, help="comma list of variants (default: every enabled variant)")
    ap.add_argument("--resume", default=None, metavar="RUN_DIR", help="a run id or a direct child path of the runs dir")
    ap.add_argument("--dry-run", action="store_true", help="preflight, then print the unit plan without training")
    ap.add_argument("--lease-wait-s", type=float, default=1800.0, help="seconds to wait for the GPU lease (stages)")
    ap.add_argument("--device", choices=("cpu", "cuda"), default=None, help="run-level device override")
    return ap


def _run(args: argparse.Namespace) -> int:
    cfg_path = cv_common.resolve_arg_path(args.config)
    abl_cfg = load_ablation_config(cfg_path)
    if args.resume is not None:
        resolve_run_dir(args.resume)  # a run id or a direct child of the runs dir, else RunDirError -> exit 2
    if args.preflight:
        checklist = preflight(abl_cfg, cfg_path, stage=args.stage, device=args.device or "cpu")
        print(json.dumps(checklist, indent=2))
        return EXIT_OK
    if args.dry_run:
        print(json.dumps(_dry_run(abl_cfg, args, cfg_path), indent=2))
        return EXIT_OK
    if args.stage is not None or args.estimate:
        what = "--estimate" if args.estimate else f"--stage {args.stage}"
        raise _fail(EXIT_CONFIG, "config_invalid", f"{what} is not available in this build (plans 09-19..09-22).")
    raise _fail(EXIT_CONFIG, "config_invalid", "Choose --preflight, --dry-run, --estimate or --stage.")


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


if __name__ == "__main__":
    sys.exit(main())
