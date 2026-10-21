"""Table-5 ablation of the AGDPF-WSI fusion model on the frozen site-preserved CV split (FUS-03; D-02, D-26..D-30, D-45).

This module holds the config loader, the per-variant materialisation onto the Phase 7 loaders, the D-02 preflight
checklist with the shared exit and reason codes, the dry-run unit plan and (09-19) the ``--stage cv`` unit loop, the
``--estimate`` budget measurement and ``--resume``, (09-20) the ``--stage analyze`` per-variant analysis and (09-21) the
``--stage sensitivity`` patient-grouped FUS-05 stage, and (09-22) the ``--stage refit`` / ``--stage freeze`` stages of FUS-04.
Every real stage runs the preflight first; ``--stage all`` is a preflight-only stage (run the stages one at a time: the
registrations between refit and freeze are the user's).
The preflight and the dry-run never train, open CUDA or read a held-out slide; ``--estimate`` and ``--stage cv`` train
through the one shared runner (:func:`wsi_ai.training.runner.run_cv_unit`, never a second loop) and read dev slides only.

Run::

    python experiments/run_ablation.py --config experiments/configs/ablation_table5.yaml --preflight
    python experiments/run_ablation.py --config experiments/configs/ablation_table5.yaml --dry-run
    python experiments/run_ablation.py --config experiments/configs/ablation_table5.yaml --estimate
    python experiments/run_ablation.py --config experiments/configs/ablation_table5.yaml --stage cv --resume <RUN>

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
1     a CV unit diverged (``training_diverged``; the run continues and records it)
2     ``config_invalid``, ``protocol_uncommitted``, ``run_dir_outside_runs``, ``budget_exceeded`` (also
      ``encoder_unavailable``, ``training_recipe_mismatch``)
3     ``split_sha_mismatch``, ``split_config_mismatch``, ``test_set_sha_mismatch``, ``pin_sha_mismatch``,
      ``protocol_sha_mismatch``, ``amendment_failed``, ``legacy_lock_key`` (also ``reference_run_mismatch``,
      ``sensitivity_variants_mismatch``, ``resume_mismatch``, ``run_dir_exists``, ``training_block_mismatch``)
4     ``test_lock_count_nonzero`` (also a test id found in a run file, or a lock count that changed during a run)
5     ``gpu_busy`` (lease or headroom failure; never a CPU fallback)
6     ``missing_features``, ``misaligned_features``
====  ==============================================================================================================

The held-out lock is read ONLY under its test-set key (``test_set_sha256``, D-42): a lock file named after the
split-file sha is a legacy key and exits 3 without its count ever being read.

``--stage cv`` (D-28/D-29) trains every (variant, repeat, fold) unit in repeat -> fold -> variant order inside ONE GPU
session per invocation (units never acquire the lease), writes the run directory below and ends every invocation with a
top-level ``run_manifest.json`` (DR-10)::

    experiments/runs/<YYYYMMDD-HHMM>_ablation_<config-sha8>/
        config.yaml  eval_protocol.yaml  run_manifest.json  [estimate.json]
        variants/<V>/config.yaml  eval_protocol.yaml  run_manifest.json  cv/{fold_{k}_rep_{r}/…, oof_predictions.jsonl}

Each ``variants/<V>`` is a Phase 7 ``cv_v0`` run (``analyze_cv.py`` / refit / registration accept it). The run-level
overrides (the device and the D-40 budget reductions ``v0_source: import`` and ``sensitivity_repeats: 1``) live in the
manifest's ``overrides`` extra and in ``deviations``; they never enter the config sha or the run id, and ``--resume``
reads them back.

``--stage analyze --resume <RUN>`` (D-31, 09-20) runs the Phase 7 ``analyze_cv`` code path in process for every
``variants/<V>`` (probes only for the protocol's ``baseline_variant`` and ``deployed_variant``, ``--skip-probes`` for the
rest), writes ``stats/v0_reproducibility.json`` (the re-run V0 against the Phase 7 reference run per (repeat, fold) unit;
a flag, not a gate) and then calls ``stats_compare`` (``stats/comparisons.json``, ``stats/table5.json``, ``REPORT.md``).

``--stage sensitivity --resume <RUN>`` (D-39, D-40, 09-21; FUS-05) needs an analysed ``--stage cv`` run. It trains the
protocol's ``cv.sensitivity.variants`` (V0 and V4) on the patient-grouped split with the identical recipe through the SAME
unit loop as ``--stage cv`` (:func:`_run_units`, ``scheme="sensitivity"``: one GPU session per invocation, the same lease rule, the
same resume and manifests) into ``sensitivity/<V>/`` (the layout of ``variants/<V>``; the run-level ``sensitivity_repeats``
override of D-40 limits it to repeat 0), analyses each of them through the Phase 7 ``analyze_cv`` path and writes the
descriptive ``sensitivity/site_effect.json`` (:func:`write_site_effect`): per variant and scheme the unit AUROC mean and SD and
the pooled-OOF AUROC per repeat with patient-cluster bootstrap CIs, the gap patient-grouped minus site-preserved and an
interpretation code. The two partitions differ, so it is a descriptive comparison: no paired test, no p-value. The stage
then re-renders ``REPORT.md`` through ``stats_compare``, which adds the sensitivity section from that JSON alone. The run
manifest keeps its cv-stage record; the stage adds a ``sensitivity`` block (status, units, lease, lock, analysis).

``--stage refit --resume <RUN>`` (D-35, 09-22; FUS-04) refits V1-V5 (never V0: R-29, ADR-36) under the pre-registered
protocol-v3 rule through :func:`refit_model.refit_from_cv_run`, the one refit implementation of the Phase 7 CLI: E is the lower
median of THAT variant's CV best epochs, the learning rate is the shared one, there is no early stopping, the weights are the
final ones and the temperature is ``variants/<V>/calibration/temperature.json``. Each variant runs with its own variant context
(``runner.variant_context``: branches, dual-path overrides, ``training.ablation`` provenance) into ``refit/<V>/`` inside ONE GPU
session of the invocation (the held lease is handed to every refit). A refused chance-level guard exits 9 ``refit_uninformative``:
that run directory stays as evidence and the stage STOPS before the next variant (a designed stop: nothing is retried, relaxed or
re-tuned; a rule change needs protocol v4 and a DECISIONS entry). ``--dry-run`` prints E, the sorted best epochs and the guard
thresholds per variant and takes no lease. ``--stage refit`` and ``--stage freeze`` need INFERENCE_PIPELINE_VERSION 1.1.0.

``--stage freeze --resume <RUN>`` (D-36, 09-22) runs only AFTER the user-approved registrations (D-38). It checks that every V1-V5
registry entry holds the refit checkpoint (full ``weights_sha256``) and that V0 equals ``run_manifest.v0_reference`` (exit 3
``frozen_set_mismatch``), re-reads the held-out lock under ``test_set_sha256`` (count != 0: exit 4) and writes
``refit/frozen_set.json`` (``refit-set/1.0``) plus ``.sha256``: registry and run references only, sorted keys, a pure function of
its inputs. It is the set of registered checkpoints Phase 16 evaluates.
"""

from __future__ import annotations

import argparse
import contextlib
import copy
import dataclasses
import hashlib
import io
import json
import math
import os
import shutil
import sys
import time
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import analyze_cv
import cv_common
import refit_model
import stats_compare
import yaml
from cv_common import (
    EXIT_CONFIG,
    EXIT_INTEGRITY,
    EXIT_ITEMS_FAILED,
    EXIT_MISSING_FEATURES,
    EXIT_OK,
    EXIT_TEST_REFUSED,
    CliError,
)
from wsi_ai.datasets.cohort_batch import COHORT_FEATURES_FILE, load_cohort_features
from wsi_ai.evaluation.cv_analysis import unit_metrics
from wsi_ai.evaluation.run_manifest import (
    RunManifestError,
    load_run_manifest,
    make_run_id,
    update_run_manifest,
    write_run_manifest,
)
from wsi_ai.features.encoder_specs import (
    UnknownEncoderError,
    encoder_availability,
    get_encoder_spec,
)
from wsi_ai.features.feature_store import list_feature_caches
from wsi_ai.inference import results as inference_results
from wsi_ai.models.checkpoint import (
    CHECKPOINT_JSON,
    DUAL_PATH_BRANCH_ROLES,
    DUAL_PATH_FUSIONS,
    MODEL_ID_PATTERN,
    PROVENANCE_SYNTHETIC,
    PROVENANCE_TRAINED,
    CheckpointError,
    cross_part_problems,
    load_checkpoint,
    read_contract,
)
from wsi_ai.models.model_card import load_model_card
from wsi_ai.privacy import PrivacyLeakError, assert_public_payload_clean
from wsi_ai.runtime.gpu_lease import GpuLeaseConfigError
from wsi_ai.runtime.gpu_session import GpuSession, _torch_cuda_available, validate_lease_mode
from wsi_ai.runtime.paths import (
    PathConfigError,
    RunDirError,
    experiments_runs_dir,
    gpu_lock_path,
    models_dir,
    processed_dir,
    relative_to_repo,
    resolve_run_dir,
    resolved_paths_summary,
    splits_dir,
)
from wsi_ai.training.bag_dataset import resolve_bags
from wsi_ai.training.runner import (
    TrainingDivergedError,
    run_cv_unit,
    selector_dims,
    unit_seed,
    variant_context,
)

ABLATION_SCHEMA = "ablation-config/1.0"
PREFLIGHT_SCHEMA = "ablation-preflight/1.0"
DRY_RUN_SCHEMA = "ablation-dry-run/1.0"
ESTIMATE_SCHEMA = "ablation-estimate/1.0"
RUN_KIND = "ablation"
ESTIMATE_FILE = "estimate.json"
V0_REPRODUCIBILITY_SCHEMA = "ablation-v0-reproducibility/1.0"
V0_REPRODUCIBILITY_FILE = "v0_reproducibility.json"  # below stats/
V0_REPRODUCIBILITY_THRESHOLD = 0.02  # flag (not gate) when a unit's V0 AUROC moved by more than this (D-30)
_FLAG_EPS = 1e-12  # float guard: |delta| = 0.02 (0.82 - 0.80 is 0.020000000000000018) is not "> 0.02"
ESTIMATE_VARIANT = "V4"  # the upper bound costs every unit as the deployed dual-path variant (D-40)
PROBE_EPOCHS = 3  # epochs of the device probes (D-29)
CPU_PREFERENCE_RATIO = 1.5  # cpu wins when its epoch time is <= 1.5 x the cuda epoch time (D-29)
HARD_STOP_HOURS = 72.0  # a projection above this, after the D-40 reductions, stops for the user's decision
OVERRIDE_KEYS = frozenset({"device", "cpu_epoch_s", "cuda_epoch_s", "v0_source", "sensitivity_repeats"})
V0_SOURCES = ("rerun", "import")
VARIANT_IDS = ("V0", "V1", "V2", "V3", "V4", "V5", "V6")
STAGES = ("cv", "analyze", "sensitivity", "refit", "freeze", "all")
STAGES_NEEDING_PIPELINE_1_1 = ("refit", "freeze", "all")  # all = cv -> analyze -> sensitivity -> refit (D-28)
REQUIRED_PIPELINE_VERSION = "1.1.0"
BRANCH_KEYS = ("resnet", "cnn", "transformer")  # ablation encoder keys; V0 uses resnet, V1-V5 cnn and/or transformer
DUAL_PATH_KEYS = ("input_norm", "align_dim", "align_activation", "align_dropout", "ca_reduction", "ca_gate")
VARIANT_KEYS = frozenset({"source", "table_row", "architecture", "branches", "fusion", "refit_model_id", "enabled"})
SENSITIVITY_VARIANTS_KEY = "variants"
SCHEMES = ("primary", "sensitivity")
SCHEME_DIRS = {"primary": "variants", "sensitivity": "sensitivity"}  # run-directory child holding each scheme's variants
REFIT_DIR = "refit"  # run-directory child holding refit/<V> and the frozen set
REFIT_MODEL_VERSION = "1.0.0"  # every ablation member is registered as v1.0.0 (D-26 ids end in _v1)
REFIT_PREVIEW_SCHEMA = "ablation-refit-preview/1.0"
FROZEN_SET_SCHEMA = "refit-set/1.0"  # D-36: the Phase 16 input
FROZEN_SET_FILE = "frozen_set.json"
SITE_EFFECT_SCHEMA = "site-effect/1.0"
SITE_EFFECT_FILE = "site_effect.json"  # below sensitivity/
SITE_EFFECT_LABEL = "descriptive sensitivity analysis; partitions differ; no paired test"
SITE_EFFECT_THRESHOLD = 0.02  # |gap| up to this is "no_material_gap" (D-39); the 1e-12 float guard is _FLAG_EPS
SITE_EFFECT_CODES = (
    "no_material_gap", "patient_grouped_higher", "patient_grouped_lower", "undefined",
)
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


def _is_zero_count(value: Any) -> bool:
    """True only for the integer 0 (a bool, a float or a missing value is not a verified zero)."""
    return isinstance(value, int) and not isinstance(value, bool) and value == 0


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
    explicit = exc.payload.get("reason") if isinstance(exc.payload, dict) else None
    if isinstance(explicit, str) and explicit:  # an explicit reason always wins over the legacy message matching
        return _fail(exc.code, explicit, message)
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


def _check_lock(inputs: cv_common.CVInputs, items: list[dict[str, Any]], *, allow_spent: bool = False) -> dict[str, Any]:
    """(h) the held-out lock, read only under ``test_set_sha256``; a legacy split-sha key exits 3, a count != 0 exits 4.

    ``allow_spent`` (16-35) lets the seed refits of a prepared ``--new-test-access`` run read a spent lock; it never writes it.
    """
    try:
        cv_common.check_no_legacy_lock(inputs)
        lock = cv_common.read_lock(inputs)
    except CliError as exc:
        legacy = isinstance(exc.payload, dict) and exc.payload.get("error") == "legacy_lock_key"
        reason = "legacy_lock_key" if legacy else ("test_set_sha_mismatch" if exc.code == EXIT_INTEGRITY else "config_invalid")
        raise _fail(exc.code, reason, str(exc)) from None
    if lock["access_count"] != 0 and not allow_spent:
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
    abl_cfg: dict[str, Any], cfg_path: Path | str, *, stage: str | None, device: str, allow_spent_lock: bool = False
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
    lock = _check_lock(inputs, items, allow_spent=allow_spent_lock)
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
    abl_cfg: dict[str, Any], inputs: cv_common.CVInputs, variants: list[str], *, scheme: str = "primary",
    repeats: int | None = None,
) -> list[dict[str, Any]]:
    """The CV units of ``variants`` in repeat -> fold -> variant order (D-29): a partial run still yields paired units.

    Every variant of one ``(repeat, fold)`` carries the same seed ``base + 100 * repeat + fold`` (read from the split and
    asserted, D-28) and the same slide lists, so only the model differs. ``repeats`` (the D-40 ``sensitivity_repeats``
    override) keeps only the units of the first ``repeats`` repeats. Nothing is trained or written.
    """
    base = inputs.split.config.seed
    units: list[dict[str, Any]] = []
    for fold in inputs.split.folds:
        if repeats is not None and fold.repeat >= repeats:
            continue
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


# --------------------------------------------------------------------------- run layout, overrides, manifests (09-19)
def _unit_log(message: str) -> None:
    print(message, file=sys.stderr, flush=True)


def _cuda_available() -> bool:
    """Whether CUDA could be used (``torch.cuda.is_available`` through the gpu_session helper; no CUDA context)."""
    return _torch_cuda_available()


def _now_iso() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _write_json_atomic(path: Path, payload: Any) -> None:
    """Registry privacy profile first (no identifier, no path), then one atomic strict-JSON write."""
    try:
        assert_public_payload_clean(payload)
    except PrivacyLeakError as exc:
        message = f"{path.name} would carry an identifier or a path."
        raise CliError(
            EXIT_TEST_REFUSED, message,
            {"error": "identifier_in_output", "file": path.name, "n_findings": len(exc.findings), "message": message},
        ) from None
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".tmp{os.getpid()}")
    try:
        tmp.write_text(json.dumps(payload, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def _load_prior_manifest(run_dir: Path) -> dict[str, Any] | None:
    """The manifest of an earlier invocation of ``run_dir`` (``None`` before the first one finished)."""
    if not (run_dir / "run_manifest.json").exists():
        return None
    try:
        manifest = load_run_manifest(run_dir)
    except RunManifestError:
        raise _fail(EXIT_INTEGRITY, "resume_mismatch", "--resume: the run manifest is unreadable.") from None
    if manifest.get("kind") != RUN_KIND:
        raise _fail(EXIT_INTEGRITY, "resume_mismatch", f"--resume: the run directory is not an {RUN_KIND} run.")
    return manifest


def _read_overrides(prior: dict[str, Any] | None) -> dict[str, Any]:
    """The run-level overrides recorded by an earlier invocation (device, timings, D-40 reductions); ``{}`` for a new run."""
    raw = prior.get("overrides") if prior else None
    if raw is None:
        return {}
    bad = not isinstance(raw, dict) or bool(set(raw) - OVERRIDE_KEYS)
    if not bad:
        bad = (
            raw.get("device", "cpu") not in ("cpu", "cuda")
            or raw.get("v0_source", "rerun") not in V0_SOURCES
            or (
                "sensitivity_repeats" in raw
                and (
                    isinstance(raw["sensitivity_repeats"], bool)
                    or not isinstance(raw["sensitivity_repeats"], int)
                    or raw["sensitivity_repeats"] < 1
                )
            )
        )
    if bad:
        raise _fail(EXIT_INTEGRITY, "resume_mismatch", "--resume: the overrides recorded in run_manifest are not valid.")
    return dict(raw)


def _merge_deviations(prior: dict[str, Any] | None, new: list[dict[str, Any]]) -> list[dict[str, Any]]:
    merged = list(prior.get("deviations") or []) if prior else []
    merged += [d for d in new if d not in merged]
    return merged


def _run_target(cfg_sha256: str, args: argparse.Namespace) -> tuple[Path, str, bool]:
    """``(run_dir, run_id, resuming)``: the resume directory, or a fresh ``<stamp>_ablation_<config-sha8>`` (not created)."""
    if args.resume is not None:
        run_dir = resolve_run_dir(args.resume)  # a run id or a direct child of the runs dir, else exit 2
        return run_dir, run_dir.name, True
    run_id = make_run_id(RUN_KIND, cfg_sha256)
    return resolve_run_dir(run_id, must_exist=False), run_id, False


def _check_resume_copies(run_dir: Path, cfg_bytes: bytes, protocol_bytes: bytes) -> None:
    """T-09-71: a run directory is resumed only by the config and the protocol it was created from (exit 3)."""
    try:
        same_config = (run_dir / "config.yaml").read_bytes() == cfg_bytes
        same_protocol = (run_dir / "eval_protocol.yaml").read_bytes() == protocol_bytes
    except OSError:
        same_config = same_protocol = False
    if not same_config:
        raise _fail(EXIT_INTEGRITY, "resume_mismatch", "--resume: the run directory was created from another ablation config.")
    if not same_protocol:
        raise _fail(EXIT_INTEGRITY, "resume_mismatch", "--resume: the protocol changed since the run directory was created.")


def _create_run_dir(run_dir: Path, cfg_bytes: bytes, protocol_bytes: bytes) -> None:
    """A fresh run directory holding the byte copies of the config and the protocol (the split files are never copied)."""
    if run_dir.exists():
        raise _fail(EXIT_INTEGRITY, "run_dir_exists", "The run directory already exists; refusing to overwrite it.")
    experiments_runs_dir().mkdir(parents=True, exist_ok=True)
    run_dir.mkdir(exist_ok=False)
    (run_dir / "config.yaml").write_bytes(cfg_bytes)
    (run_dir / "eval_protocol.yaml").write_bytes(protocol_bytes)


# --------------------------------------------------------------------------- variant contexts (D-25, D-29, D-30)
@dataclasses.dataclass
class _VariantRun:
    """One variant of a run: its loaded inputs, its context (D-25), its units and the sha its units must carry."""

    variant: str
    cfg: dict[str, Any]
    inputs: cv_common.CVInputs
    ctx: Any  # CVContext
    specs: list[Any]
    specs_by_key: dict[tuple[int, int], Any]
    unit_sha: str  # the config sha ``unit_complete`` compares; only an imported V0 differs from inputs.config_sha256
    imported: set[tuple[int, int]] = dataclasses.field(default_factory=set)
    scheme: str = "primary"

    def directory(self, run_dir: Path) -> Path:
        """``<run>/variants/<V>`` (primary) or ``<run>/sensitivity/<V>`` (the patient-grouped scheme)."""
        return run_dir / SCHEME_DIRS[self.scheme] / self.variant


def _with_device(ctx: Any, device: str) -> Any:
    """``ctx`` with another training device (a run-level override; the config sha is unaffected)."""
    return dataclasses.replace(ctx, training_config=dataclasses.replace(ctx.training_config, device=device))


def _assert_equal_training_blocks(blocks: dict[str, Any]) -> None:
    """D-30: the ``training`` block of every variant is byte-equal."""
    dumped = {yaml.safe_dump(block, sort_keys=True) for block in blocks.values()}
    if len(dumped) != 1:
        raise _fail(EXIT_INTEGRITY, "training_block_mismatch", "The variants' training blocks are not byte-equal (D-30).")


def _build_variants(
    abl_cfg: dict[str, Any], cfg_path: Path, pf: SimpleNamespace, *, device: str, variants: list[str], run_dir: Path,
    run_id: str, lr: float, scheme: str = "primary", repeats: int | None = None,
) -> tuple[Any, dict[str, _VariantRun]]:
    """``(base context, {variant: _VariantRun})`` of ``variants`` (D-25): the base context comes from V0's inputs, every
    variant replaces only its branch set, overrides and the ``variant`` / ``ablation`` / ``config_sha256`` cfg keys.

    ``scheme`` ``sensitivity`` builds the patient-grouped contexts (the inputs are ``pf.sensitivity``, the variants live under
    ``sensitivity/<V>``, ``repeats`` keeps the first repeats only) from the very same recipe: the D-30 byte-equality of the
    ``training`` blocks is asserted over the primary AND the sensitivity configs. ``branch_dims`` come from the pinned
    caches (``runner.selector_dims``), never from a config. Nothing trains here.
    """
    base_inputs = pf.inputs if scheme == "primary" else pf.sensitivity
    base = cv_common.build_cv_context(base_inputs, base_inputs.cfg, learning_rate=lr)
    cfgs = {v: materialise_variant_config(abl_cfg, v, device=device, scheme=scheme) for v in (
        enabled_variants(abl_cfg) if scheme == "primary" else sensitivity_variants(abl_cfg)
    )}
    blocks = {v: cfg["training"] for v, cfg in cfgs.items()}
    if scheme != "primary":
        blocks.update({
            f"primary:{v}": materialise_variant_config(abl_cfg, v, device=device)["training"] for v in cfgs
        })
    _assert_equal_training_blocks(blocks)
    sid0 = base_inputs.dev_ids[0]
    deployed = pf.protocol["deployed_variant"]
    built: dict[str, _VariantRun] = {}
    for variant in variants:
        cfg = cfgs[variant]
        if variant == "V0":
            inputs = base_inputs
        else:
            try:
                inputs = cv_common.load_cv_inputs(cfg, cfg_path, cfg_bytes=variant_bytes(cfg))
            except CliError as exc:
                raise _reason_for_inputs(exc) from None
        selectors, roles = cv_common.build_selectors(inputs)
        overrides = dict(base.model_overrides)
        if cfg["architecture"] == "dual_path_abmil":
            dims = selector_dims(processed_dir(), selectors, sid0, inputs.pins[sid0])
            overrides.update(cfg["dual_path"])
            overrides["branch_dims"] = list(dims)
        ablation = {
            "variant_id": variant,
            "table5_row": abl_cfg["variants"][variant].get("table_row"),
            "ablation_run_id": run_id,
            "eval_protocol_sha256": inputs.protocol_sha256,
            "cv_split_sha256": inputs.split_sha256,
            "test_set_sha256": inputs.split.test_set_sha256,
            "deployed_by_protocol": variant == deployed,
        }
        ctx = variant_context(
            base,
            architecture=cfg["architecture"],
            selectors=selectors,
            encoder_roles=roles,
            model_overrides=overrides,
            cfg_updates={"variant": variant, "config_sha256": inputs.config_sha256, "ablation": ablation},
        )
        specs = cv_common.unit_specs(
            inputs.split, repeats=None if repeats is None else range(repeats), folds=None, lr=lr,
            prefix=cfg["model_id_prefix"], base_dir=run_dir / SCHEME_DIRS[scheme] / variant / "cv", variant=variant,
        )
        built[variant] = _VariantRun(
            variant=variant, cfg=cfg, inputs=inputs, ctx=ctx, specs=specs,
            specs_by_key={(s.repeat, s.fold): s for s in specs}, unit_sha=inputs.config_sha256, scheme=scheme,
        )
    return base, built


def _check_pairing(vruns: dict[str, _VariantRun], plan: list[dict[str, Any]], lr: float) -> None:
    """D-29/D-30, T-09-73: for every (repeat, fold) all variants carry the same seed, learning rate and slide lists, the same
    split and held-out set, and resolve the same pinned extraction per slide."""
    first = next(iter(vruns.values()))
    for vr in vruns.values():
        same = (
            vr.inputs.split_sha256 == first.inputs.split_sha256
            and vr.inputs.split.test_set_sha256 == first.inputs.split.test_set_sha256
            and vr.inputs.dev_ids == first.inputs.dev_ids
            and vr.inputs.test_ids == first.inputs.test_ids
        )
        if not same:
            raise _fail(EXIT_INTEGRITY, "split_config_mismatch", "The variants do not share one split and development set.")
        if vr.inputs.pins != first.inputs.pins:
            raise _fail(
                EXIT_MISSING_FEATURES, "misaligned_features", "The variants resolve different extraction ids for a slide."
            )
    groups: dict[tuple[int, int], list[Any]] = {}
    for unit in plan:
        spec = vruns[unit["variant"]].specs_by_key[(unit["repeat"], unit["fold"])]
        groups.setdefault((unit["repeat"], unit["fold"]), []).append(spec)
    for (repeat, fold), specs in groups.items():
        key = lambda s: (s.seed, s.learning_rate, tuple(s.train_ids), tuple(s.inner_val_ids), tuple(s.outer_val_ids))  # noqa: E731
        if len({key(s) for s in specs}) != 1 or specs[0].learning_rate != float(lr):
            raise _fail(
                EXIT_INTEGRITY, "split_config_mismatch",
                f"The variants of unit (repeat {repeat}, fold {fold}) differ in seed, learning rate or slide lists.",
            )
        if specs[0].seed != unit_seed(repeat, fold, base=first.inputs.split.config.seed):
            raise _fail(EXIT_INTEGRITY, "split_config_mismatch", "A unit seed differs from seed + 100 * repeat + fold.")


def _check_pins(vr: _VariantRun) -> None:
    """Every development slide resolves at its pinned extraction in every variant (exit 6), before the lease."""
    with cv_common.runtime_errors():
        cv_common.preflight_features(vr.ctx, vr.inputs)  # a missing cache: exit 6 missing_features
    bags, _, _ = resolve_bags(
        processed_dir(), vr.inputs.dataset, list(vr.inputs.dev_ids), list(vr.ctx.selectors),
        extraction_ids=vr.ctx.extraction_ids,
    )
    wrong = [b.slide_id for b in bags if b.extraction_id != vr.inputs.pins.get(b.slide_id)]
    if wrong:
        raise _fail(
            EXIT_MISSING_FEATURES, "misaligned_features",
            f"{len(wrong)} development slide(s) resolve another extraction than their pin in {vr.variant}.",
            n_misaligned=len(wrong),
        )


def _write_variant_files(run_dir: Path, vruns: dict[str, _VariantRun], protocol_bytes: bytes) -> None:
    """``<V>/config.yaml`` (the materialised bytes) and the protocol copy of each variant directory; then D-30 on the
    written files."""
    for vr in vruns.values():
        directory = vr.directory(run_dir)
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "config.yaml").write_bytes(vr.inputs.cfg_bytes)
        (directory / "eval_protocol.yaml").write_bytes(protocol_bytes)
    _assert_equal_training_blocks({
        v: yaml.safe_load((vr.directory(run_dir) / "config.yaml").read_bytes())["training"] for v, vr in vruns.items()
    })


def _train_one(vr: _VariantRun, spec: Any, ctx: Any, run_dir: Path) -> tuple[str, Any]:
    """Reset, train and persist ONE unit through ``run_cv_unit``: ``("done", result)`` or ``("diverged", error)``."""
    cv_common.reset_unit_dir(spec, vr.directory(run_dir) / "cv")
    try:
        result = run_cv_unit(spec, ctx, log=_unit_log)
    except TrainingDivergedError as exc:  # record the unit and go on (07-16 WR-02 decision)
        cv_common.write_unit_failure(spec, exc)
        return "diverged", exc
    cv_common.write_jsonl_atomic(Path(spec.unit_dir) / "oof.jsonl", result.oof_rows)
    return "done", result


# --------------------------------------------------------------------------- V0 import override (D-29, D-40)
def _block_sha(block: Any) -> str:
    return hashlib.sha256(json.dumps(block, sort_keys=True, allow_nan=False).encode("utf-8")).hexdigest()


def _training_recipe(training: dict[str, Any]) -> dict[str, Any]:
    """A unit's effective training config without the per-unit seed and the run-level device (both may differ)."""
    return {k: v for k, v in training.items() if k not in ("seed", "device")}


def _device_family(device: Any) -> str:
    return str(device).split(":")[0]


def _prepare_v0_import(
    abl_cfg: dict[str, Any], cfg_path: Path, pf: SimpleNamespace, vr: _VariantRun, run_dir: Path, lr: float, device: str
) -> list[dict[str, Any]]:
    """Copy the Phase 7 V0 units into ``variants/V0`` after checking split, protocol chain and training block (exit 3).

    The reference run was already preflighted (D-02(d)); this re-checks the unit reports it is about to hand over: every
    report must carry the reference config sha, the planned seed and a training-config block whose sha equals the
    ablation V0's effective one (seed and device excluded). The copied units keep their reference model ids, so the
    specs of the imported V0 are rewritten and ``vr.unit_sha`` becomes the reference config sha (resume then skips them).
    Returns the ``deviations[]`` entries (the import itself, and a device difference when there is one).
    """
    inputs = pf.inputs
    try:
        ref_dir = resolve_run_dir(str(_resolve(cfg_path, abl_cfg["reference_runs"]["v0_cv"])))
        manifest = load_run_manifest(ref_dir)
    except (RunDirError, RunManifestError, PathConfigError):
        raise _fail(EXIT_CONFIG, "config_invalid", "reference_runs.v0_cv is not usable for the V0 import.") from None

    def mismatch(what: str) -> CliError:
        return _fail(EXIT_INTEGRITY, "reference_run_mismatch", f"The V0 import is refused: {what} differs from the reference run.")

    run_inputs = manifest.get("inputs") if isinstance(manifest.get("inputs"), dict) else {}
    if (run_inputs.get("cv_split") or {}).get("sha256") != inputs.split_sha256:
        raise mismatch("the split sha")
    if (run_inputs.get("eval_protocol") or {}).get("sha256") != _v2_protocol_sha(pf.protocol, inputs.protocol_sha256):
        raise mismatch("the protocol chain")
    if manifest.get("learning_rate") != lr:
        raise mismatch("the learning rate")
    models = {
        (m.get("repeat"), m.get("fold")): m.get("model_id")
        for m in manifest.get("models") or [] if isinstance(m, dict) and m.get("role") == "cv_unit"
    }
    if set(models) != set(vr.specs_by_key) or any(not isinstance(v, str) for v in models.values()):
        raise mismatch("the unit set")
    ref_sha = (manifest.get("config") or {}).get("sha256")
    ours = _training_recipe(dataclasses.asdict(vr.ctx.training_config))
    ours_sha = _block_sha(ours)
    devices: set[str] = set()
    for repeat, fold in sorted(models):
        try:
            report = json.loads((ref_dir / "cv" / f"fold_{fold}_rep_{repeat}" / "report.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raise mismatch("a unit report") from None
        spec = vr.specs_by_key[(repeat, fold)]
        if (report.get("config_sha256") != ref_sha) or (report.get("unit") or {}).get("seed") != spec.seed:
            raise mismatch("a unit's config sha or seed")
        if _block_sha(_training_recipe(report.get("training_config") or {})) != ours_sha:
            raise mismatch("the training block")
        devices.add(_device_family((report.get("device") or {}).get("device")))
    deviations: list[dict[str, Any]] = [{
        "kind": "v0_source_import", "decision": "D-40", "reference_run": ref_dir.name, "n_units": len(models),
        "message": "V0 CV units were copied from the Phase 7 reference run instead of being retrained.",
    }]
    if devices != {_device_family(device)}:
        deviations.append({
            "kind": "v0_import_device_difference", "decision": "D-29", "reference_devices": sorted(devices),
            "ablation_device": _device_family(device),
            "message": "The imported V0 units were trained on another device than this run's.",
        })
    cv_dir = run_dir / "variants" / "V0" / "cv"
    imported: dict[tuple[int, int], Any] = {}
    for (repeat, fold), model_id in models.items():
        spec = dataclasses.replace(vr.specs_by_key[(repeat, fold)], model_id=model_id)
        imported[(repeat, fold)] = spec
        if not cv_common.unit_complete(spec, ref_sha):
            cv_common.reset_unit_dir(spec, cv_dir)
            shutil.copytree(ref_dir / "cv" / f"fold_{fold}_rep_{repeat}", Path(spec.unit_dir))
    vr.specs_by_key.update(imported)
    vr.specs = [imported.get((s.repeat, s.fold), s) for s in vr.specs]
    vr.unit_sha = ref_sha
    vr.imported = set(imported)
    return deviations


# --------------------------------------------------------------------------- top-level manifest (DR-10)
def _lease_extra(block: dict[str, Any]) -> dict[str, Any]:
    """D-29 ``run_manifest.lease``: ``{mode: per_invocation, wait_s, hold_s}`` or ``{mode: not_required}``."""
    if block["mode"] == "per_invocation":
        return {"mode": "per_invocation", "wait_s": block["wait_s"], "hold_s": block["hold_s"]}
    return {"mode": "not_required"}


def _write_top_manifest(
    run_dir: Path, run_id: str, cfg_path: Path, cfg_sha256: str, pf: SimpleNamespace, checklist: dict[str, Any],
    prior: dict[str, Any] | None, *, status: str, overrides: dict[str, Any], deviations: list[dict[str, Any]],
    lease_blk: dict[str, Any], lock_blk: dict[str, Any], extra: dict[str, Any],
) -> None:
    """The top-level ``run_manifest.json``, written at the END of every invocation (DR-10): the core keys cannot change
    afterwards, so the mutable state (``overrides``, ``deviations``) is rewritten here and read back by ``--resume``."""
    inputs = pf.inputs
    dataset_meta = inputs.task.extra.get("dataset") or {}
    encoders = next((i["detail"] for i in checklist["items"] if i["id"] == "f"), [])
    started = (prior or {}).get("run_started_at") or (prior or {}).get("created_at") or _now_iso()
    write_run_manifest(
        run_dir,
        run_id=run_id,
        kind=RUN_KIND,
        honesty_level=inputs.honesty_level,
        config_path=cfg_path,
        config_sha256=cfg_sha256,
        data={
            "task_id": inputs.task.task_id,
            "dataset_sha256": inputs.dataset.sha256,
            "label_csv_sha256": dataset_meta.get("label_csv_sha256"),
            "cohort_id": dataset_meta.get("cohort_id"),
            "source": "cohort",
        },
        split={
            "kind": "cv",
            "path": relative_to_repo(inputs.split_path),
            "sha256": inputs.split_sha256,
            "test_set_sha256": inputs.split.test_set_sha256,
        },
        models=[],
        encoders=encoders,
        seeds={"cv": inputs.split.config.seed, "unit_seed_rule": "seed+100*repeat+fold"},
        gpu_lease=lease_blk,
        test_access={
            "status": "locked",
            "test_access_count": int(lock_blk["access_count_after"]),
            "test_set_sha256": lock_blk["test_set_sha256"],
        },
        deviations=deviations,
        status=status,
        extra={
            "inputs": {
                "cv_split": {"path": relative_to_repo(inputs.split_path), "sha256": inputs.split_sha256},
                "cohort_extractions": {"path": relative_to_repo(inputs.registry_path), "sha256": inputs.registry_sha256},
                "patient_split": {"path": relative_to_repo(pf.sensitivity.split_path), "sha256": pf.sensitivity.split_sha256},
                "eval_protocol": {"sha256": inputs.protocol_sha256, "protocol_version": pf.protocol.get("protocol_version")},
                "shared_hparams": {"path": relative_to_repo(inputs.shared_path), "sha256": inputs.shared_sha256},
            },
            "overrides": overrides,
            "lease": _lease_extra(lease_blk),
            "v0_reference": checklist["v0_reference"],
            "test_lock": dict(lock_blk),
            "run_started_at": started,
            **extra,
        },
    )


def _open_session(base: Any, lease_cfg: tuple[str, float, str | None, float], purpose: str) -> Any:
    """The ONE GPU session of an invocation (acquire -> Ollama unload -> headroom -> CUDA); units never acquire (D-29)."""
    return cv_common.open_gpu_session(base, lease_cfg, holder_id=f"run_ablation:{os.getpid()}", purpose=purpose)


@contextlib.contextmanager
def _session_for(
    base: Any, lease_cfg: tuple[str, float, str | None, float], purpose: str, *, needed: bool = True,
    created_run_dir: Path | None = None,
) -> Iterator[GpuSession]:
    """The GPU session of a stage, opened only when there is work for it (WR-04).

    ``needed=False`` (a resume in which every unit is already complete) yields an idle session without waiting for the
    shared GPU lease, unloading Ollama models or initialising CUDA; its summary reads ``required: false``.
    ``created_run_dir`` is the run directory THIS invocation just created: when the session cannot be opened (a busy GPU
    is the documented, expected exit 5) the directory is removed again, so a retry never leaves an orphan
    ``<stamp>_ablation_<sha8>`` behind. A failure AFTER the session opened keeps the directory as evidence.
    """
    if not needed:
        yield GpuSession(required=False, mode=lease_cfg[0])
        return
    stack = contextlib.ExitStack()
    try:
        session = stack.enter_context(_open_session(base, lease_cfg, purpose))
    except BaseException:
        if created_run_dir is not None:
            refit_model._remove_created(created_run_dir)  # noqa: SLF001 - the one remover of the refit CLI (runs dir only)
        raise
    with stack:
        yield session


def _validate_lease(lease_cfg: tuple[str, float, str | None, float], device: str) -> None:
    try:
        validate_lease_mode(lease_cfg[0], device)
    except GpuLeaseConfigError as exc:
        raise _fail(EXIT_CONFIG, "config_invalid", str(exc)) from None


def _finish_checks(run_dir: Path, vruns: dict[str, _VariantRun], pf: SimpleNamespace, scanned: list[str], lock_changed: bool) -> None:
    """The run-end scans (variants first, then the whole run directory) and the lock-count verdict (exit 4)."""
    for variant in scanned:
        cv_common.final_scan(vruns[variant].directory(run_dir), vruns[variant].inputs)
    cv_common.final_scan(run_dir, pf.inputs)
    if lock_changed:
        cv_common.raise_lock_changed()


# --------------------------------------------------------------------------- the unit loop of both schemes (D-28, D-29, D-30)
@dataclasses.dataclass
class _UnitsOutcome:
    """What one pass of :func:`_run_units` leaves behind for its stage to write into the top-level manifest."""

    vruns: dict[str, _VariantRun]
    plan: list[dict[str, Any]]
    track: dict[str, dict[str, list[dict[str, Any]]]]
    variants_info: dict[str, Any]
    lease_blk: dict[str, Any]
    lock_blk: dict[str, Any]
    lock_before: dict[str, Any]
    changed: bool

    @property
    def n_failed(self) -> int:
        return sum(len(t["failed"]) for t in self.track.values())

    @property
    def n_completed(self) -> int:
        return sum(len(t["completed"]) for t in self.track.values())

    @property
    def n_resumed(self) -> int:
        return sum(len(t["resumed"]) for t in self.track.values())

    @property
    def status(self) -> str:
        return "refused_test_lock" if self.changed else ("units_failed" if self.n_failed else "completed")


def _run_units(
    scheme: str, abl_cfg: dict[str, Any], cfg_path: Path, pf: SimpleNamespace, run_dir: Path, *, run_id: str, device: str,
    lease_cfg: tuple[str, float, str | None, float], lr: float, selected: list[str], known_info: dict[str, Any],
    deviations: list[dict[str, Any]], v0_import: bool = False, fresh_copies: tuple[bytes, bytes] | None = None,
    repeats: int | None = None,
) -> _UnitsOutcome:
    """The ONE unit loop of the ablation, shared by ``--stage cv`` (``scheme="primary"``, ``variants/<V>``) and ``--stage
    sensitivity`` (``scheme="sensitivity"``, ``sensitivity/<V>``): the same recipe, contexts, lease rule, resume and manifests.

    Every pre-lease check (pairing, test ids, pins, the lock count) runs first; only then is the run directory created
    (``fresh_copies`` = the config and protocol bytes of a fresh run, ``None`` for a resumed directory), the variant files
    written and the units trained, repeat -> fold -> variant, inside one GPU session. A diverged unit is recorded and the
    loop goes on. ``known_info`` holds the per-variant records of earlier invocations; ``deviations`` collects the
    ``v0_source: import`` records (primary only). ``repeats`` keeps only the first repeats (the D-40 override).
    """
    inputs = pf.inputs if scheme == "primary" else pf.sensitivity
    with cv_common.runtime_errors():
        base, vruns = _build_variants(
            abl_cfg, cfg_path, pf, device=device, variants=selected, run_dir=run_dir, run_id=run_id, lr=lr,
            scheme=scheme, repeats=repeats,
        )
    plan = unit_plan(abl_cfg, inputs, selected, scheme=scheme, repeats=repeats)
    _check_pairing(vruns, plan, lr)
    cv_common.check_no_test_ids([s for vr in vruns.values() for s in vr.specs], inputs)  # D-03(c): before any bag
    for vr in vruns.values():
        _check_pins(vr)  # exit 6 before the lease and before a run directory exists
    lock_before = cv_common.lock_status(inputs)  # legacy key -> 3, a non-zero count -> 4

    if fresh_copies is not None:  # a resumed directory exists and its config and protocol copies were verified already
        _create_run_dir(run_dir, *fresh_copies)
    _write_variant_files(run_dir, vruns, inputs.protocol_bytes)
    if v0_import and "V0" in vruns:
        deviations += _prepare_v0_import(abl_cfg, cfg_path, pf, vruns["V0"], run_dir, lr, device)

    track: dict[str, dict[str, list[dict[str, Any]]]] = {v: {"completed": [], "failed": [], "resumed": []} for v in vruns}
    started = time.monotonic()
    purpose = "ablation_cv" if scheme == "primary" else "ablation_sensitivity"
    needs_training = any(
        (unit["repeat"], unit["fold"]) not in vruns[unit["variant"]].imported
        and not cv_common.unit_complete(
            vruns[unit["variant"]].specs_by_key[(unit["repeat"], unit["fold"])], vruns[unit["variant"]].unit_sha
        )
        for unit in plan
    )
    with cv_common.runtime_errors(), _session_for(
        base, lease_cfg, purpose, needed=needs_training, created_run_dir=run_dir if fresh_copies is not None else None
    ) as session:
        unit_ctxs = {v: dataclasses.replace(vr.ctx, lease=session.lease) for v, vr in vruns.items()}
        for index, unit in enumerate(plan, 1):
            variant = unit["variant"]
            vr = vruns[variant]
            spec = vr.specs_by_key[(unit["repeat"], unit["fold"])]
            entry = {"repeat": spec.repeat, "fold": spec.fold}
            if (spec.repeat, spec.fold) in vr.imported:
                track[variant]["completed"].append({**entry, "source": "imported"})
            elif cv_common.unit_complete(spec, vr.unit_sha):
                track[variant]["resumed"].append(entry)
                track[variant]["completed"].append(entry)
            else:
                outcome, detail = _train_one(vr, spec, unit_ctxs[variant], run_dir)
                if outcome == "done":
                    track[variant]["completed"].append(entry)
                else:
                    track[variant]["failed"].append({**entry, "status": "diverged", "stage": detail.stage})
            if session.lease is not None:
                session.lease.update_holder(progress={"done": index, "total": len(plan)})
        lease_summary = session.summary()
        hold_s = time.monotonic() - started

    if cv_common.sha256_file(inputs.split_path) != inputs.split_sha256:
        raise _fail(EXIT_INTEGRITY, "split_sha_mismatch", "The frozen split file changed during the run.")
    lock_after = cv_common.read_lock(inputs)
    changed = cv_common.lock_changed(lock_before, lock_after)  # decided BEFORE a completed manifest exists (CR-01)
    lease_blk = cv_common.lease_block(lease_summary, hold_s)
    lock_blk = cv_common.lock_block(lock_before, lock_after)

    variants_info: dict[str, Any] = dict(known_info)
    for variant, vr in vruns.items():
        t = track[variant]
        done = {(u["repeat"], u["fold"]) for u in t["completed"]}
        done_specs = [sp for sp in vr.specs if (sp.repeat, sp.fold) in done]
        directory = vr.directory(run_dir)
        cv_common.aggregate_oof(directory, done_specs, vr.inputs)
        reports = [json.loads((Path(sp.unit_dir) / "report.json").read_text(encoding="utf-8")) for sp in done_specs]
        status = "refused_test_lock" if changed else ("units_failed" if t["failed"] else "completed")
        ablation = {"run_id": run_id, "variant": variant, "table5_row": abl_cfg["variants"][variant].get("table_row")}
        if scheme == "sensitivity":
            ablation["scheme"] = scheme
        cv_common.write_cv_manifest(
            directory, run_id=f"{run_id}__{'sens_' if scheme == 'sensitivity' else ''}{variant.lower()}",
            inputs=vr.inputs, lease=lease_blk, lock=lock_blk,
            units_completed=t["completed"], units_failed=t["failed"], n_units_total=len(vr.specs),
            units_resumed=t["resumed"], reports=reports, learning_rate=lr, status=status,
            extra={"ablation": ablation},
        )
        variants_info[variant] = {
            "status": status, "n_units_total": len(vr.specs), "n_completed": len(t["completed"]),
            "n_failed": len(t["failed"]), "n_resumed": len(t["resumed"]),
            "n_imported": len(vr.imported),
        }
    return _UnitsOutcome(
        vruns=vruns, plan=plan, track=track, variants_info=variants_info, lease_blk=lease_blk, lock_blk=lock_blk,
        lock_before=lock_before, changed=changed,
    )


def _diverged_error(n_failed: int) -> CliError:
    message = f"{n_failed} CV unit(s) diverged; the run continued and recorded them."
    return CliError(
        EXIT_ITEMS_FAILED, message,
        {"error": "training_diverged", "reason": "training_diverged", "n_failed": n_failed, "message": message,
         "exit_code": EXIT_ITEMS_FAILED},
    )


# --------------------------------------------------------------------------- --stage cv (D-28, D-29, D-30)
def run_cv_stage(abl_cfg: dict[str, Any], cfg_path: Path | str, args: argparse.Namespace, run_dir: Path) -> int:
    """Train every selected (variant, repeat, fold) unit, repeat -> fold -> variant, through ``run_cv_unit`` (D-29).

    ``run_dir`` is the target directory: the ``--resume`` directory, or a fresh ``<stamp>_ablation_<config-sha8>`` that
    is created only after the preflight and every pre-lease check passed. One GPU session per invocation (units never
    acquire the lease; a lease or headroom failure exits 5 and never falls back to the CPU). A diverged unit is recorded
    and the loop continues; the invocation then exits 1 after writing everything it can.
    """
    cfg_path = Path(cfg_path).resolve()
    cfg_bytes = cfg_path.read_bytes()
    cfg_sha256 = hashlib.sha256(cfg_bytes).hexdigest()
    resuming = args.resume is not None
    run_id = run_dir.name
    prior = _load_prior_manifest(run_dir) if resuming else None
    overrides = _read_overrides(prior)
    device = args.device or overrides.get("device") or "cpu"

    checklist, pf = _run_preflight(abl_cfg, cfg_path, stage="cv", device=device)
    inputs = pf.inputs
    lease_cfg = cv_common.lease_settings(args, abl_cfg)
    _validate_lease(lease_cfg, device)
    if resuming:
        _check_resume_copies(run_dir, cfg_bytes, inputs.protocol_bytes)
    selected = _select_variants(args.variants, enabled_variants(abl_cfg))
    lr = cv_common.protocol_learning_rate(inputs)
    deviations: list[dict[str, Any]] = []
    if overrides.get("device") not in (None, device):
        deviations.append({
            "kind": "device_override_changed", "decision": "D-29", "from": overrides["device"], "to": device,
            "message": "The training device of a resumed run differs from the one recorded earlier.",
        })
    overrides = {**overrides, "device": device}

    done = _run_units(
        "primary", abl_cfg, cfg_path, pf, run_dir, run_id=run_id, device=device, lease_cfg=lease_cfg, lr=lr,
        selected=selected, known_info=dict((prior or {}).get("variants") or {}), deviations=deviations,
        v0_import=overrides.get("v0_source") == "import",
        fresh_copies=None if resuming else (cfg_bytes, inputs.protocol_bytes),
    )
    top_status = done.status
    _write_top_manifest(
        run_dir, run_id, cfg_path, cfg_sha256, pf, checklist, prior, status=top_status, overrides=overrides,
        deviations=_merge_deviations(prior, deviations), lease_blk=done.lease_blk, lock_blk=done.lock_blk,
        extra={
            "stage": "cv",
            "variants": done.variants_info,
            "units": {
                "planned": len(done.plan), "completed": done.n_completed, "failed": done.n_failed,
                "resumed": done.n_resumed,
            },
        },
    )
    _finish_checks(run_dir, done.vruns, pf, list(done.vruns), done.changed)
    print(json.dumps({
        "run_id": run_id,
        "run_dir": relative_to_repo(run_dir),
        "honesty_level": inputs.honesty_level,
        "stage": "cv",
        "device": device,
        "variants": {v: done.variants_info[v] for v in done.vruns},
        "n_units": len(done.plan),
        "n_completed": done.n_completed,
        "n_resumed_skipped": done.n_resumed,
        "n_failed": done.n_failed,
        "overrides": overrides,
        "test_ids_absent": True,
        "resolved_paths": resolved_paths_summary(run_dir=run_dir, gpu_lock=gpu_lock_path()),
    }, indent=2))
    if done.n_failed:
        raise _diverged_error(done.n_failed)
    return EXIT_OK


# --------------------------------------------------------------------------- --stage analyze (D-30, D-31)
def _call_cli(main_fn: Any, argv: list[str]) -> dict[str, Any]:
    """``main_fn(argv)`` in process with its stdout / stderr captured; a non-zero code is propagated as a CliError.

    The stdout of a successful call is its one JSON object (parsed and returned).
    """
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = main_fn(argv)
    if code != EXIT_OK:
        lines = err.getvalue().strip().splitlines()
        try:
            payload = json.loads(lines[-1])
        except (IndexError, ValueError):
            payload = {"error": "analysis_failed", "message": "an analysis step failed", "exit_code": code}
        raise CliError(code, str(payload.get("message", "an analysis step failed")), payload)
    try:
        return json.loads(out.getvalue())
    except ValueError:
        return {}


def _analysis_n_boot(args: argparse.Namespace, protocol: dict[str, Any]) -> int:
    """The bootstrap size of an analysis: ``--n-boot`` (synthetic speed-ups), else the protocol's ``bootstrap.B``."""
    try:
        return int(args.n_boot) if args.n_boot is not None else int(protocol["bootstrap"]["B"])
    except (KeyError, TypeError, ValueError):
        return analyze_cv.DEFAULT_N_BOOT


def _analyze_directory(directory: Path, args: argparse.Namespace, *, n_boot: int, probes: bool) -> dict[str, Any]:
    """The Phase 7 ``analyze_cv`` code path in process for ONE variant directory (``variants/<V>`` or ``sensitivity/<V>``).

    ``probes`` false adds ``--skip-probes``. The one helper behind both ``--stage analyze`` and ``--stage sensitivity``.
    """
    argv = ["--run", str(directory), "--n-boot", str(n_boot), "--probe-permutations", str(args.probe_permutations)]
    if not probes:
        argv.append("--skip-probes")
    if args.qc_csv is not None:
        argv += ["--qc-csv", str(args.qc_csv)]
    done = _call_cli(analyze_cv.main, argv)
    return {"probes": "ran" if probes else "skipped", "n_files": len(done.get("files", []))}


def _v0_unit_aucs(cv_dir: Path, folds: Any, class_names: list[str]) -> dict[tuple[int, int], float | None]:
    aucs: dict[tuple[int, int], float | None] = {}
    for fold in folds:
        path = cv_dir / f"fold_{fold.fold}_rep_{fold.repeat}" / "oof.jsonl"
        if path.is_file():
            aucs[(fold.repeat, fold.fold)] = unit_metrics(cv_common.read_jsonl(path), class_names)["roc_auc"]
    return aucs


def _write_v0_reproducibility(
    run_dir: Path, abl_cfg: dict[str, Any], cfg_path: Path, pf: SimpleNamespace, overrides: dict[str, Any]
) -> dict[str, Any]:
    """``stats/v0_reproducibility.json``: the re-run V0 against the Phase 7 reference run, per (repeat, fold) unit (D-30).

    The pairing and the flag follow ``run_cv.reproducibility_payload`` (the same 0.02 threshold with the 1e-12 float
    guard; a flag, not a gate; EVALUATION §8 eng. 8). A unit with an undefined AUROC on either side is listed, not compared.
    """
    try:
        ref_dir = resolve_run_dir(str(_resolve(cfg_path, abl_cfg["reference_runs"]["v0_cv"])))
    except (RunDirError, PathConfigError):
        raise _fail(EXIT_CONFIG, "config_invalid", "reference_runs.v0_cv is not usable for the reproducibility check.") from None
    class_names = list(pf.inputs.task.class_names)
    folds = list(pf.inputs.split.folds)
    ours = _v0_unit_aucs(run_dir / "variants" / "V0" / "cv", folds, class_names)
    reference = _v0_unit_aucs(ref_dir / "cv", folds, class_names)
    units = []
    for key in sorted(set(ours) | set(reference)):
        a, b = ours.get(key), reference.get(key)
        delta = abs(a - b) if a is not None and b is not None else None
        units.append({"repeat": key[0], "fold": key[1], "ablation_auc": a, "reference_auc": b, "abs_delta": delta})
    deltas = [u["abs_delta"] for u in units if u["abs_delta"] is not None]
    max_delta = max(deltas) if deltas else None
    payload = {
        "schema": V0_REPRODUCIBILITY_SCHEMA,
        "reference_run_id": ref_dir.name,
        "v0_source": overrides.get("v0_source", "rerun"),
        "comparable": max_delta is not None,
        "units": units,
        "n_compared": len(deltas),
        "max_abs_delta": max_delta,
        "threshold": V0_REPRODUCIBILITY_THRESHOLD,
        "flagged": max_delta is not None and max_delta > V0_REPRODUCIBILITY_THRESHOLD + _FLAG_EPS,
        "note": "flag, not a gate (EVALUATION \u00a78 eng. 8)",
    }
    _write_json_atomic(run_dir / "stats" / V0_REPRODUCIBILITY_FILE, payload)
    return payload


def run_analyze_stage(abl_cfg: dict[str, Any], cfg_path: Path | str, args: argparse.Namespace, run_dir: Path) -> int:
    """Analyse every ``variants/<V>`` through ``analyze_cv`` and then aggregate with ``stats_compare`` (D-31).

    Needs ``--resume <RUN>`` of a completed ``--stage cv`` run. The preflight runs first (protocol, split and lock are
    re-verified; the run directory is resumed only by the config and protocol it was created from). The probes (the most
    expensive part) run only for the protocol's ``baseline_variant`` and ``deployed_variant``; every other variant is
    analysed with ``--skip-probes``. A failing step stops the stage with that step's exit code. Nothing trains here.
    """
    cfg_path = Path(cfg_path).resolve()
    if args.resume is None:
        raise _fail(EXIT_CONFIG, "config_invalid", "--stage analyze needs --resume <RUN> of a completed --stage cv run.")
    if args.variants is not None:
        raise _fail(EXIT_CONFIG, "config_invalid", "--stage analyze analyses every enabled variant; it takes no --variants.")
    prior = _load_prior_manifest(run_dir)
    if prior is None:
        raise _fail(EXIT_CONFIG, "config_invalid", "--resume: the run has no run_manifest.json; run --stage cv first.")
    overrides = _read_overrides(prior)
    device = args.device or overrides.get("device") or "cpu"
    checklist, pf = _run_preflight(abl_cfg, cfg_path, stage="analyze", device=device)
    inputs = pf.inputs
    _check_resume_copies(run_dir, cfg_path.read_bytes(), inputs.protocol_bytes)
    if prior.get("status") != "completed":
        raise _fail(
            EXIT_CONFIG, "incomplete_run",
            f"The ablation run is not complete (manifest status {prior.get('status')!r}); finish --stage cv first.",
        )
    lock_before = cv_common.lock_status(inputs)  # legacy key -> 3, a non-zero count -> 4

    protocol = pf.protocol
    probe_variants = {protocol["baseline_variant"], protocol["deployed_variant"]}
    n_boot = _analysis_n_boot(args, protocol)
    variants = enabled_variants(abl_cfg)
    analysed: dict[str, Any] = {}
    for variant in variants:
        directory = run_dir / "variants" / variant
        if not directory.is_dir():
            raise _fail(EXIT_CONFIG, "incomplete_run", f"The variant directory of {variant} is missing; finish --stage cv first.")
        analysed[variant] = _analyze_directory(directory, args, n_boot=n_boot, probes=variant in probe_variants)
        _unit_log(f"analyzed {variant} (probes {analysed[variant]['probes']})")

    reproducibility = _write_v0_reproducibility(run_dir, abl_cfg, cfg_path, pf, overrides)
    compared = _call_cli(stats_compare.main, ["--run-dir", str(run_dir), "--render-report"])

    lock_after = cv_common.read_lock(inputs)
    changed = cv_common.lock_changed(lock_before, lock_after)
    cv_common.final_scan(run_dir, inputs)  # test ids / identifiers anywhere in the run directory -> exit 4
    update_run_manifest(
        run_dir,
        analysis={"stage": "analyze", "n_boot": n_boot, "probe_permutations": int(args.probe_permutations), "variants": analysed},
    )
    if changed:
        cv_common.raise_lock_changed()
    print(json.dumps({
        "run_id": run_dir.name,
        "run_dir": relative_to_repo(run_dir),
        "honesty_level": inputs.honesty_level,
        "stage": "analyze",
        "variants": analysed,
        "n_boot": n_boot,
        "v0_reproducibility": {
            "max_abs_delta": reproducibility["max_abs_delta"], "flagged": reproducibility["flagged"],
            "v0_source": reproducibility["v0_source"],
        },
        "stats_compare": compared,
        "test_ids_absent": True,
        "resolved_paths": resolved_paths_summary(run_dir=run_dir, gpu_lock=gpu_lock_path()),
    }, indent=2))
    return EXIT_OK


# --------------------------------------------------------------------------- --stage sensitivity (D-39, D-40; FUS-05)
def classify_gap(gap: float | None, threshold: float = SITE_EFFECT_THRESHOLD) -> str:
    """The ``interpretation_code`` of a gap (patient-grouped minus site-preserved AUROC), D-39.

    ``|gap| <= threshold`` is ``no_material_gap`` (a 1e-12 float guard keeps ``0.82 - 0.80``, which is
    ``0.020000000000000018``, on the inside), a larger positive gap ``patient_grouped_higher``, a larger negative one
    ``patient_grouped_lower``, a missing or non-finite one ``undefined``. A descriptive code, never a test result.
    """
    if not _is_finite_number(gap):
        return "undefined"
    if abs(gap) <= threshold + _FLAG_EPS:
        return "no_material_gap"
    return "patient_grouped_higher" if gap > 0 else "patient_grouped_lower"


def _read_summary(directory: Path) -> dict[str, Any]:
    path = directory / "cv" / "summary.json"
    try:
        summary = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise _fail(
            EXIT_CONFIG, "incomplete_run", f"{directory.parent.name}/{directory.name} has no readable cv/summary.json; analyse it first."
        ) from None
    if not isinstance(summary, dict):
        raise _fail(EXIT_CONFIG, "incomplete_run", f"{directory.parent.name}/{directory.name}/cv/summary.json is not an object.")
    return summary


def _repeat_index(key: str) -> int:
    return int(key.rsplit("_", 1)[-1])


def _scheme_effect(directory: Path) -> dict[str, Any]:
    """One scheme of one variant for ``site_effect.json``, read from its ``cv/summary.json`` and ``run_manifest.json`` only.

    The unit AUROC mean and SD come from ``metrics.roc_auc``; the pooled-OOF AUROC of each repeat with its patient-cluster
    bootstrap CI (``cluster_key`` ``patient_key``, B and seed as ``analyze_cv`` recorded them) from ``pooled_oof``. A missing
    field means the variant was not analysed completely (exit 2), it is never filled in with a guess.
    """
    summary = _read_summary(directory)
    try:
        manifest = load_run_manifest(directory)
    except RunManifestError:
        raise _fail(EXIT_CONFIG, "incomplete_run", f"{directory.name} has no readable run_manifest.json.") from None
    where = f"{directory.parent.name}/{directory.name}"
    try:
        roc = summary["metrics"]["roc_auc"]
        pooled_raw = summary["pooled_oof"]
        pooled: dict[str, Any] = {}
        for key in sorted(pooled_raw, key=_repeat_index):
            block = pooled_raw[key]["roc_auc"]
            pooled[key] = {
                "auroc": block["value"], "ci95": block["ci95"], "n_clusters": block["n_clusters"],
                "n_samples": block["n_samples"], "undefined_resamples": block["undefined_resamples"],
            }
        values = roc["unit_values"]
        effect = {
            "n_units": len(values), "n_units_defined": sum(1 for v in values if v is not None), "n_repeats": len(pooled),
            "unit_auroc_mean": roc["mean"], "unit_auroc_sd": roc["sd"], "pooled_oof": pooled,
        }
    except (KeyError, TypeError, ValueError):
        raise _fail(EXIT_CONFIG, "incomplete_run", f"{where}/cv/summary.json lacks the AUROC fields; analyse it again.") from None
    analysis = manifest.get("analysis") if isinstance(manifest.get("analysis"), dict) else {}
    effect["bootstrap"] = {
        "cluster_key": "patient_key", "stratified_by_label": True, "method": "percentile",
        "n_boot": analysis.get("n_boot"), "seed": analysis.get("bootstrap_seed"),
    }
    sha = ((manifest.get("inputs") or {}).get("cv_split") or {}).get("sha256")
    if not _is_sha(sha):
        raise _fail(EXIT_CONFIG, "incomplete_run", f"{where} records no split sha.")
    return {**effect, "_split_sha256": sha}


def _is_finite_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _difference(a: Any, b: Any) -> float | None:
    """``a - b`` for two finite numbers, else ``None``."""
    return float(a) - float(b) if _is_finite_number(a) and _is_finite_number(b) else None


def write_site_effect(
    run_dir: Path, protocol: dict[str, Any], *, variants: list[str] | None = None
) -> dict[str, Any]:
    """``sensitivity/site_effect.json``: the descriptive comparison of site-preserved and patient-grouped CV (D-39, FUS-05).

    Reads ONLY the per-variant ``cv/summary.json`` (and ``run_manifest.json``) of ``variants/<V>`` (site-preserved) and
    ``sensitivity/<V>`` (patient-grouped) for the protocol's ``cv.sensitivity.variants``. Per variant ``gap`` is
    patient-grouped minus site-preserved, as the unit-mean AUROC gap and as the pooled-OOF AUROC gap of every repeat both
    schemes have; ``interpretation_code`` classifies the unit-mean gap with :func:`classify_gap`. The two partitions differ, so
    the file carries the fixed label and no test statistic or p-value. Both schemes' split shas must equal the ones the run
    manifest pins (exit 3). The D-40 ``sensitivity_repeats`` override is recorded when it was applied.
    """
    run_dir = Path(run_dir)
    cv_block = protocol.get("cv") if isinstance(protocol.get("cv"), dict) else {}
    overlay = cv_block.get("sensitivity") if isinstance(cv_block.get("sensitivity"), dict) else {}
    names = list(variants if variants is not None else overlay.get("variants") or [])
    if not names:
        raise _fail(EXIT_CONFIG, "config_invalid", "The protocol names no cv.sensitivity.variants.")
    try:
        manifest = load_run_manifest(run_dir)
    except RunManifestError:
        raise _fail(EXIT_CONFIG, "incomplete_run", "The run has no readable run_manifest.json.") from None
    pinned = manifest.get("inputs") if isinstance(manifest.get("inputs"), dict) else {}
    expected = {
        "site_preserved": (pinned.get("cv_split") or {}).get("sha256"),
        "patient_grouped": (pinned.get("patient_split") or {}).get("sha256"),
    }
    blocks: dict[str, Any] = {}
    shas: dict[str, set[str]] = {"site_preserved": set(), "patient_grouped": set()}
    for variant in names:
        schemes = {
            "site_preserved": _scheme_effect(run_dir / SCHEME_DIRS["primary"] / variant),
            "patient_grouped": _scheme_effect(run_dir / SCHEME_DIRS["sensitivity"] / variant),
        }
        for name, effect in schemes.items():
            shas[name].add(effect.pop("_split_sha256"))
        site, patient = schemes["site_preserved"], schemes["patient_grouped"]
        pooled = {
            key: _difference(patient["pooled_oof"][key]["auroc"], site["pooled_oof"][key]["auroc"])
            for key in patient["pooled_oof"] if key in site["pooled_oof"]
        }
        unit_gap = _difference(patient["unit_auroc_mean"], site["unit_auroc_mean"])
        blocks[variant] = {
            "site_preserved": site,
            "patient_grouped": patient,
            "gap": {"unit_mean": unit_gap, "pooled": pooled},
            "interpretation_code": classify_gap(unit_gap),
        }
    for name, found in shas.items():
        if len(found) != 1 or expected[name] not in found:
            raise _fail(
                EXIT_INTEGRITY, "split_sha_mismatch",
                f"The {name} variant runs were not all trained on the split the run manifest pins.",
            )
    overrides = manifest.get("overrides") if isinstance(manifest.get("overrides"), dict) else {}
    boot = protocol.get("bootstrap") if isinstance(protocol.get("bootstrap"), dict) else {}
    payload = {
        "schema": SITE_EFFECT_SCHEMA,
        "label": SITE_EFFECT_LABEL,
        "split_sha256s": expected,
        "gap_definition": "patient_grouped minus site_preserved",
        "interpretation_rule": {
            "basis": "gap.unit_mean", "threshold": SITE_EFFECT_THRESHOLD, "float_guard": _FLAG_EPS,
            "codes": list(SITE_EFFECT_CODES),
        },
        "protocol_bootstrap_B": boot.get("B"),
        "overrides": {"sensitivity_repeats": overrides["sensitivity_repeats"]} if "sensitivity_repeats" in overrides else {},
        "variants": blocks,
    }
    _write_json_atomic(run_dir / SCHEME_DIRS["sensitivity"] / SITE_EFFECT_FILE, payload)
    return payload


def run_sensitivity_stage(abl_cfg: dict[str, Any], cfg_path: Path | str, args: argparse.Namespace, run_dir: Path) -> int:
    """FUS-05: train and analyse the protocol's sensitivity variants on the patient-grouped split, then write ``site_effect.json``.

    Needs ``--resume <RUN>`` of an analysed ``--stage cv`` run (the site-preserved side of the comparison is read from
    ``variants/<V>/cv/summary.json``). The preflight runs first, so the patient split, the primary sha, the protocol's
    ``cv.sensitivity.variants`` (exit 3) and the shared held-out lock (count 0, exit 4) are re-verified. The units go through
    the same loop as ``--stage cv`` (:func:`_run_units`), honouring the D-40 ``sensitivity_repeats`` override recorded in the
    run manifest. Each ``sensitivity/<V>`` is then analysed through ``analyze_cv`` (probes for the protocol's baseline and
    deployed variants), ``site_effect.json`` is written, ``REPORT.md`` is re-rendered with its section and the lock count is
    re-read at the end. A diverged unit exits 1 like the cv stage (recorded, no analysis, no ``site_effect.json``). The
    run manifest's own status stays that of the cv stage unless the lock count moved. Nothing here ever reads a held-out slide.
    """
    cfg_path = Path(cfg_path).resolve()
    if args.resume is None:
        raise _fail(EXIT_CONFIG, "config_invalid", "--stage sensitivity needs --resume <RUN> of an analysed --stage cv run.")
    if args.variants is not None:
        raise _fail(
            EXIT_CONFIG, "config_invalid",
            "--stage sensitivity trains the protocol's sensitivity variants; it takes no --variants.",
        )
    prior = _load_prior_manifest(run_dir)
    if prior is None:
        raise _fail(EXIT_CONFIG, "config_invalid", "--resume: the run has no run_manifest.json; run --stage cv first.")
    overrides = _read_overrides(prior)
    device = args.device or overrides.get("device") or "cpu"
    cfg_bytes = cfg_path.read_bytes()
    _, pf = _run_preflight(abl_cfg, cfg_path, stage="sensitivity", device=device)
    inputs, sens, protocol = pf.inputs, pf.sensitivity, pf.protocol
    lease_cfg = cv_common.lease_settings(args, abl_cfg)
    _validate_lease(lease_cfg, device)
    _check_resume_copies(run_dir, cfg_bytes, inputs.protocol_bytes)
    if prior.get("status") != "completed":
        raise _fail(
            EXIT_CONFIG, "incomplete_run",
            f"The ablation run is not complete (manifest status {prior.get('status')!r}); finish --stage cv first.",
        )
    selected = sensitivity_variants(abl_cfg)
    for variant in selected:
        if not (run_dir / SCHEME_DIRS["primary"] / variant / "cv" / "summary.json").is_file():
            raise _fail(
                EXIT_CONFIG, "incomplete_run",
                f"variants/{variant} is not analysed; run --stage analyze before --stage sensitivity.",
            )
    asked = overrides.get("sensitivity_repeats")
    repeats = asked if asked is not None and asked < sens.split.config.n_repeats else None  # D-40, re-applied on resume
    lr = cv_common.protocol_learning_rate(inputs)

    done = _run_units(
        "sensitivity", abl_cfg, cfg_path, pf, run_dir, run_id=run_dir.name, device=device, lease_cfg=lease_cfg, lr=lr,
        selected=selected, known_info=dict((prior.get("sensitivity") or {}).get("variants") or {}), deviations=[],
        repeats=repeats,
    )
    block: dict[str, Any] = {
        "status": done.status,
        "variants": done.variants_info,
        "units": {
            "planned": len(done.plan), "completed": done.n_completed, "failed": done.n_failed, "resumed": done.n_resumed,
        },
        "repeats": repeats if repeats is not None else sens.split.config.n_repeats,
        "sensitivity_repeats_override": asked,
        "split_sha256": sens.split_sha256,
        "primary_split_sha256": inputs.split_sha256,
        "lease": _lease_extra(done.lease_blk),
        "test_lock": dict(done.lock_blk),
    }
    update_run_manifest(
        run_dir, sensitivity=block, **({"status": "refused_test_lock"} if done.changed else {})
    )
    _finish_checks(run_dir, done.vruns, pf, list(done.vruns), done.changed)  # scans; exit 4 when the lock count moved

    analysed: dict[str, Any] = {}
    effect: dict[str, Any] = {}
    compared: dict[str, Any] = {}
    n_boot = _analysis_n_boot(args, protocol)
    if not done.n_failed:
        probe_variants = {protocol["baseline_variant"], protocol["deployed_variant"]}
        for variant in selected:
            analysed[variant] = _analyze_directory(
                done.vruns[variant].directory(run_dir), args, n_boot=n_boot, probes=variant in probe_variants
            )
            _unit_log(f"analyzed sensitivity/{variant} (probes {analysed[variant]['probes']})")
        site_effect = write_site_effect(run_dir, protocol, variants=selected)
        compared = _call_cli(stats_compare.main, ["--run-dir", str(run_dir), "--render-report"])  # adds the REPORT section
        effect = {
            v: {"gap_unit_mean": b["gap"]["unit_mean"], "interpretation_code": b["interpretation_code"]}
            for v, b in site_effect["variants"].items()
        }
        lock_changed_after = cv_common.lock_changed(done.lock_before, cv_common.read_lock(inputs))
        cv_common.final_scan(run_dir, inputs)  # test ids / identifiers anywhere in the run directory -> exit 4
        update_run_manifest(
            run_dir,
            sensitivity={
                **block, "analysis": {"n_boot": n_boot, "variants": analysed},
                "site_effect": {"file": f"{SCHEME_DIRS['sensitivity']}/{SITE_EFFECT_FILE}", "variants": effect},
            },
            **({"status": "refused_test_lock"} if lock_changed_after else {}),
        )
        if lock_changed_after:
            cv_common.raise_lock_changed()
    print(json.dumps({
        "run_id": run_dir.name,
        "run_dir": relative_to_repo(run_dir),
        "honesty_level": inputs.honesty_level,
        "stage": "sensitivity",
        "device": device,
        "variants": {v: done.variants_info[v] for v in done.vruns},
        "n_units": len(done.plan),
        "n_completed": done.n_completed,
        "n_resumed_skipped": done.n_resumed,
        "n_failed": done.n_failed,
        "sensitivity_repeats": block["repeats"],
        "overrides": overrides,
        "analysis": analysed,
        "site_effect": effect,
        "stats_compare": compared,
        "test_ids_absent": True,
        "resolved_paths": resolved_paths_summary(run_dir=run_dir, gpu_lock=gpu_lock_path()),
    }, indent=2))
    if done.n_failed:
        raise _diverged_error(done.n_failed)
    return EXIT_OK


# --------------------------------------------------------------------------- --stage refit (D-35, protocol v3; FUS-04)
def _refit_selection(text: str | None, abl_cfg: dict[str, Any]) -> list[str]:
    """The variants a refit stage covers: ``--variants`` or every enabled variant but V0; V0 is never refit (R-29, ADR-36)."""
    wanted = [part.strip() for part in (text or "").split(",") if part.strip()]
    if "V0" in wanted:
        raise _fail(
            EXIT_CONFIG, "config_invalid",
            "V0 is never refit (R-29): the registered Phase 7 model is the V0 of the frozen set; --variants must name V1-V5.",
        )
    return _select_variants(text, [v for v in enabled_variants(abl_cfg) if v != "V0"])


def _refit_set(abl_cfg: dict[str, Any]) -> list[str]:
    """The variants a complete refit set holds: every enabled variant but V0."""
    return [v for v in enabled_variants(abl_cfg) if v != "V0"]


def _refit_context_hook(vr: _VariantRun) -> Any:
    """The ``context_hook`` of ``refit_from_cv_run``: ``runner.variant_context`` with this variant's own architecture,
    selectors, dual-path overrides and ``ablation`` provenance (the very context its CV units trained with, D-25)."""
    updates = {key: vr.ctx.cfg[key] for key in ("variant", "config_sha256", "ablation")}

    def hook(ctx: Any) -> Any:
        return variant_context(
            ctx, architecture=vr.ctx.architecture, selectors=vr.ctx.selectors, encoder_roles=vr.ctx.encoder_roles,
            model_overrides=vr.ctx.model_overrides, cfg_updates=updates,
        )

    return hook


def refit_variant_with_seed(
    abl_cfg: dict[str, Any], cfg_path: Path | str, ablation_run_dir: Path, *, variant: str, seed: int, model_id: str,
    run_dir: Path, run_id: str, lease_cfg: tuple[str, float, str | None, float], held_lease: Any = None,
    session_held: bool = False, device: str | None = None, allow_spent_lock: bool = False,
) -> dict[str, Any]:
    """Refit ONE variant of an analysed ablation run with another ``seed`` through the one refit core (16-07, D-08, C9).

    The same calls ``run_refit_stage`` makes for one variant: the materialised variant config, ``variant_bytes``, the
    variant's own context (``_refit_context_hook``), the cv directory ``variants/<V>`` and its calibration temperature, the
    pre-registered protocol-v3 epoch count; only ``refit_from_cv_run(..., seed=seed)`` differs, and the output goes to
    ``run_dir`` (a direct or nested child of the runs directory) under ``model_id``. The device is the one recorded in the
    ablation run's manifest unless ``device`` is given (16-15: ``evaluate_test.py --stage seed-refits --device``).
    ``allow_spent_lock`` (16-35) lets a run prepared with ``--new-test-access --reason`` refit on a spent lock: the lock is
    read only and the refit core still refuses when its count moves. V0 is
    never refit (R-29); nothing here reads a test slide: ``refit_from_cv_run`` trains on
    ``split.refit`` only and scans its own run directory for test ids. Returns the refit summary of
    :func:`refit_model.refit_from_cv_run`. Raises ``ValueError`` for V0 or an unknown variant, ``TypeError`` for a non-integer seed, and
    :class:`CliError` (D-45 shape) for an unanalysed run.
    """
    if isinstance(seed, bool) or not isinstance(seed, int):
        raise TypeError("seed must be an integer")
    if variant == "V0":
        raise ValueError("V0 is never refit (R-29): the registered Phase 7 model is the V0 of the frozen set.")
    if variant not in _refit_set(abl_cfg):
        raise ValueError(f"{variant!r} is not an enabled refit variant {_refit_set(abl_cfg)}.")
    cfg_path = Path(cfg_path).resolve()
    ablation_run_dir = Path(ablation_run_dir)
    prior = _load_prior_manifest(ablation_run_dir)
    if prior is None:
        raise _fail(EXIT_CONFIG, "config_invalid", "The ablation run has no run_manifest.json; run --stage cv first.")
    if prior.get("status") != "completed":
        raise _fail(
            EXIT_CONFIG, "incomplete_run",
            f"The ablation run is not complete (manifest status {prior.get('status')!r}); finish --stage cv first.",
        )
    directory = ablation_run_dir / SCHEME_DIRS["primary"] / variant
    if not (directory / "cv" / "summary.json").is_file() or not (directory / "calibration" / "temperature.json").is_file():
        raise _fail(EXIT_CONFIG, "incomplete_run", f"variants/{variant} is not analysed; run --stage analyze first.")
    device = device or _read_overrides(prior).get("device") or "cpu"
    _validate_lease(lease_cfg, device)
    _, pf = _run_preflight(abl_cfg, cfg_path, stage="refit", device=device, allow_spent_lock=allow_spent_lock)
    lr = cv_common.protocol_learning_rate(pf.inputs)
    with cv_common.runtime_errors():
        _, vruns = _build_variants(
            abl_cfg, cfg_path, pf, device=device, variants=[variant], run_dir=ablation_run_dir,
            run_id=ablation_run_dir.name, lr=lr,
        )
    vr = vruns[variant]
    _check_pins(vr)  # exit 6 before the lease and before any refit directory exists
    return refit_model.refit_from_cv_run(
        vr.cfg, cfg_path, vr.directory(ablation_run_dir), model_id=model_id, model_version=REFIT_MODEL_VERSION,
        lease_cfg=lease_cfg, run_dir=run_dir, run_id=run_id, cfg_bytes=variant_bytes(vr.cfg),
        context_hook=_refit_context_hook(vr), held_lease=held_lease, session_held=session_held, log=_unit_log, seed=seed,
        allow_spent_lock=allow_spent_lock,
    )


def _refit_completed(refit_dir: Path) -> dict[str, Any] | None:
    """The manifest of a refit run that completed (guard passed, scan clean), else ``None``."""
    if not (refit_dir / "run_manifest.json").is_file():
        return None
    try:
        manifest = load_run_manifest(refit_dir)
    except RunManifestError:
        return None
    done = manifest.get("kind") == refit_model.REFIT_MANIFEST_KIND and manifest.get("status") == "completed"
    return manifest if done else None


def _refit_member(manifest: dict[str, Any]) -> dict[str, Any]:
    """The manifest's one refit model plus the pre-registered epoch count, as recorded in the ablation manifest."""
    models = [m for m in manifest.get("models") or [] if isinstance(m, dict) and m.get("role") == "refit"]
    rule = manifest.get("refit_rule") if isinstance(manifest.get("refit_rule"), dict) else {}
    return {
        "model_id": models[0].get("model_id") if models else None,
        "weights_sha256": models[0].get("weights_sha256") if models else None,
        "epochs": rule.get("epochs"),
    }


def _refit_preview(
    variants: dict[str, _VariantRun], run_dir: Path, cfg_path: Path
) -> dict[str, Any]:
    """``{variant: {E, best_epochs_sorted, n_units, statistic, guard}}`` from the CV runs and the protocol; no lease,
    no CUDA, nothing written (Open Question 2, Pitfall 7): the E and the guard are visible before the GPU is taken."""
    preview: dict[str, Any] = {}
    for variant, vr in variants.items():
        cv_run = cv_common.load_completed_cv_run(vr.directory(run_dir))
        facts = cv_common.check_preregistration("refit", vr.inputs, vr.cfg, cfg_path)
        if facts["refit_rule"] is None:
            raise _fail(EXIT_CONFIG, "config_invalid", "A refit needs protocol v3 (the pre-registered refit rule, ADR-38).")
        try:
            epochs, source = refit_model.epochs_from_cv_run(cv_run, facts["refit_rule"])
        except ValueError as exc:
            raise _fail(EXIT_CONFIG, "config_invalid", str(exc)) from None
        preview[variant] = {
            "E": epochs, "best_epochs_sorted": source["best_epochs_sorted"], "n_units": source["n_units"],
            "statistic": source["statistic"], "guard": facts["refit_rule"]["guard"],
            "model_id": vr.cfg["refit_model_id"], "temperature_at_bound": cv_run.temperature.get("at_bound"),
        }
    return preview


def _refit_prechecks(vruns: dict[str, _VariantRun], run_dir: Path, cfg_path: Path, todo: list[str]) -> None:
    """Every refusal a refit would raise BEFORE its lease, for every variant still to refit, so that no GPU session is taken
    for a stage that is bound to stop (exit 2/3/4): the CV run, the pre-registered rule and E, and the temperature bound."""
    _refit_preview({v: vruns[v] for v in todo}, run_dir, cfg_path)
    for variant in todo:
        refit_model.check_temperature_not_at_bound(cv_common.load_completed_cv_run(vruns[variant].directory(run_dir)))


def run_refit_stage(
    abl_cfg: dict[str, Any], cfg_path: Path | str, args: argparse.Namespace, run_dir: Path, *, preview: bool = False
) -> int:
    """FUS-04: refit V1-V5 under the pre-registered protocol-v3 rule through the ONE refit implementation (D-35).

    Needs ``--resume <RUN>`` of an analysed ``--stage cv`` run. Each variant goes through
    :func:`refit_model.refit_from_cv_run` with its own variant context (the shared runner, so the dual-path overrides and
    ``training.ablation`` provenance are exactly those of its CV units), the cv directory ``variants/<V>``, the D-26 model id
    and the run directory ``refit/<V>``, all inside ONE GPU session of the invocation. E is the lower median of THAT
    variant's CV best epochs, the learning rate is the shared one, there is no early stopping, the weights are the final
    ones and the temperature is ``variants/<V>/calibration/temperature.json``. V0 is never refit (``--variants V0`` exits 2).

    A refused guard exits 9 ``refit_uninformative``: that run directory stays as evidence and the stage STOPS before the next
    variant (a designed stop; nothing is retried, relaxed or re-tuned, a rule change needs protocol v4). A variant whose
    refit completed earlier is not refit again. ``preview=True`` (``--dry-run``) prints E, the sorted best epochs and the
    guard thresholds per variant and takes no lease.
    """
    cfg_path = Path(cfg_path).resolve()
    selected = _refit_selection(args.variants, abl_cfg)
    prior = _load_prior_manifest(run_dir)
    if prior is None:
        raise _fail(EXIT_CONFIG, "config_invalid", "--resume: the run has no run_manifest.json; run --stage cv first.")
    overrides = _read_overrides(prior)
    device = args.device or overrides.get("device") or "cpu"
    _, pf = _run_preflight(abl_cfg, cfg_path, stage="refit", device=device)  # (i): INFERENCE_PIPELINE_VERSION 1.1.0
    inputs = pf.inputs
    lease_cfg = cv_common.lease_settings(args, abl_cfg)
    _validate_lease(lease_cfg, device)
    _check_resume_copies(run_dir, cfg_path.read_bytes(), inputs.protocol_bytes)
    if prior.get("status") != "completed":
        raise _fail(
            EXIT_CONFIG, "incomplete_run",
            f"The ablation run is not complete (manifest status {prior.get('status')!r}); finish --stage cv first.",
        )
    for variant in selected:
        directory = run_dir / SCHEME_DIRS["primary"] / variant
        if not (directory / "cv" / "summary.json").is_file() or not (directory / "calibration" / "temperature.json").is_file():
            raise _fail(
                EXIT_CONFIG, "incomplete_run",
                f"variants/{variant} is not analysed; run --stage analyze before --stage refit.",
            )
    lr = cv_common.protocol_learning_rate(inputs)
    with cv_common.runtime_errors():
        base, vruns = _build_variants(
            abl_cfg, cfg_path, pf, device=device, variants=selected, run_dir=run_dir, run_id=run_dir.name, lr=lr
        )
    if preview:
        shown = _refit_preview(vruns, run_dir, cfg_path)
        print(json.dumps({
            "schema": REFIT_PREVIEW_SCHEMA, "stage": "refit", "dry_run": True, "honesty_level": inputs.honesty_level,
            "rule": "protocol v3: E = lower median of the variant's CV best epochs, constant lr, no early stopping, final weights",
            "variants": shown,
        }, indent=2))
        return EXIT_OK
    for vr in vruns.values():
        _check_pins(vr)  # exit 6 before the lease and before any refit directory exists
    lock_before = cv_common.lock_status(inputs)  # legacy key -> 3, a non-zero count -> 4

    known = dict((prior.get("refit") or {}).get("variants") or {})
    results: dict[str, Any] = dict(known)
    started = time.monotonic()
    refit_root = run_dir / REFIT_DIR
    current: str | None = None
    try:
        todo = [v for v in selected if _refit_completed(refit_root / v) is None]
        for current in todo:  # ``current`` names the variant a refusal belongs to
            _refit_prechecks(vruns, run_dir, cfg_path, [current])
        current = None
        with cv_common.runtime_errors(), _session_for(base, lease_cfg, "ablation_refit", needed=bool(todo)) as session:
            for variant in selected:
                current = variant
                vr = vruns[variant]
                refit_dir = refit_root / variant
                earlier = _refit_completed(refit_dir)
                if earlier is not None:
                    results[variant] = {"status": "resumed", "run": f"{REFIT_DIR}/{variant}", **_refit_member(earlier)}
                    continue
                summary = refit_model.refit_from_cv_run(
                    vr.cfg, cfg_path, vr.directory(run_dir), model_id=vr.cfg["refit_model_id"],
                    model_version=REFIT_MODEL_VERSION, lease_cfg=lease_cfg, run_dir=refit_dir,
                    run_id=f"{run_dir.name}__refit_{variant}", cfg_bytes=variant_bytes(vr.cfg),
                    context_hook=_refit_context_hook(vr), held_lease=session.lease, session_held=True, log=_unit_log,
                )
                results[variant] = {
                    "status": "completed", "run": f"{REFIT_DIR}/{variant}", "model_id": summary["model_id"],
                    "weights_sha256": summary["weights_sha256"], "epochs": summary["refit_epochs"],
                }
                if session.lease is not None:
                    session.lease.update_holder(progress={"done": len(results), "total": len(selected)})
            lease_summary = session.summary()
            hold_s = time.monotonic() - started
    except CliError as exc:  # a designed stop (exit 9) or a failure: record where the stage stopped, then propagate
        payload = dict(exc.payload) if isinstance(exc.payload, dict) else exc.stderr_payload()
        payload.setdefault("reason", payload.get("error", "refit_failed"))  # the D-45 {error, reason, message} shape
        stopped_at = current or next((v for v in selected if v not in results), None)
        update_run_manifest(run_dir, refit={
            "status": "stopped", "stopped_at": stopped_at, "exit_code": exc.code, "reason": payload["reason"],
            "variants": results,
        })
        raise CliError(exc.code, str(exc), payload) from None

    block = {
        "status": "completed" if all(v in results for v in _refit_set(abl_cfg)) else "partial",
        "variants": results,
        "lease": _lease_extra(cv_common.lease_block(lease_summary, hold_s)),
        "model_version": REFIT_MODEL_VERSION,
    }
    update_run_manifest(run_dir, refit=block)
    lock_after = cv_common.read_lock(inputs)
    changed = cv_common.lock_changed(lock_before, lock_after)
    cv_common.final_scan(run_dir, inputs)  # test ids / identifiers anywhere in the run directory -> exit 4
    if changed:
        cv_common.raise_lock_changed()
    print(json.dumps({
        "run_id": run_dir.name,
        "run_dir": relative_to_repo(run_dir),
        "honesty_level": inputs.honesty_level,
        "stage": "refit",
        "device": device,
        "variants": {v: results[v] for v in selected},
        "status": block["status"],
        "test_ids_absent": True,
        "resolved_paths": resolved_paths_summary(run_dir=run_dir, gpu_lock=gpu_lock_path()),
    }, indent=2))
    return EXIT_OK



# --------------------------------------------------------------------------- --stage freeze (D-36, R-29; FUS-04)
def _mismatch(message: str) -> CliError:
    return _fail(EXIT_INTEGRITY, "frozen_set_mismatch", message)


def _registered(model_id: str, expected_sha: str, what: str, *, card: bool) -> dict[str, Any]:
    """The registry entry of ``model_id``: a readable contract whose FULL ``weights_sha256`` equals ``expected_sha``
    (and, for a member registered in Phase 9, a valid ``model_card.json``); else exit 3 ``frozen_set_mismatch``."""
    entry = models_dir() / model_id
    try:
        contract = read_contract(entry)
        contract_bytes = (entry / CHECKPOINT_JSON).read_bytes()
    except (CheckpointError, OSError):
        raise _mismatch(f"{what}: no registered checkpoint {model_id!r} in the model registry.") from None
    if contract.model_id != model_id:
        raise _mismatch(f"{what}: the registry entry {model_id!r} holds another model id.")
    if not _is_sha(contract.weights_sha256) or contract.weights_sha256 != expected_sha:
        raise _mismatch(f"{what}: the registered weights_sha256 of {model_id!r} differs from the expected checkpoint's.")
    if card and load_model_card(entry) is None:
        raise _mismatch(f"{what}: {model_id!r} is in the registry without a valid model card (not registered by register_model.py).")
    calibration = contract.calibration if isinstance(contract.calibration, dict) else {}
    return {
        "model_id": model_id,
        "weights_sha256": contract.weights_sha256,
        "contract_sha256": hashlib.sha256(contract_bytes).hexdigest(),
        "temperature": calibration.get("temperature"),
        "checkpoint_ref": f"registry:{model_id}",
    }


def _refit_checkpoint_facts(
    variant: str, refit_dir: Path, model_id: str, run_dir: Path, inputs: cv_common.CVInputs
) -> tuple[str, str]:
    """``(weights_sha256 of the refit checkpoint, manifest created_at)`` after checking that the refit run is the completed,
    clean, guard-passed refit of ``variant`` made under THIS protocol and ablation run (exit 2 incomplete, 3 mismatch)."""
    manifest = _refit_completed(refit_dir)
    if manifest is None:
        raise _fail(
            EXIT_CONFIG, "incomplete_run",
            f"refit/{variant} has no completed refit run; run --stage refit (and register it) before --stage freeze.",
        )
    if manifest.get("test_ids_absent") is not True:
        raise _mismatch(f"refit/{variant} was not verified free of test ids.")
    if not _is_zero_count(manifest.get("test_access_count")):
        raise _fail(EXIT_TEST_REFUSED, "test_lock_count_nonzero", f"refit/{variant} recorded a held-out test access.")
    recorded = (manifest.get("inputs") or {}).get("eval_protocol") if isinstance(manifest.get("inputs"), dict) else None
    if not isinstance(recorded, dict) or recorded.get("sha256") != inputs.protocol_sha256:
        raise _mismatch(f"refit/{variant} was made under another evaluation protocol file.")
    member = _refit_member(manifest)
    if member["model_id"] != model_id or not _is_sha(member["weights_sha256"]):
        raise _mismatch(f"refit/{variant} does not list the checkpoint {model_id!r}.")
    try:
        contract = read_contract(refit_dir / "checkpoint" / model_id)
    except (CheckpointError, OSError):
        raise _mismatch(f"refit/{variant}: the refit checkpoint cannot be read.") from None
    if contract.weights_sha256 != member["weights_sha256"]:
        raise _mismatch(f"refit/{variant}: the checkpoint on disk differs from the one its manifest lists.")
    block = contract.training.get("ablation") if isinstance(contract.training, dict) else None
    block = block if isinstance(block, dict) else {}
    expected = {
        "variant_id": variant, "ablation_run_id": run_dir.name, "eval_protocol_sha256": inputs.protocol_sha256,
        "test_set_sha256": inputs.split.test_set_sha256,
    }
    wrong = sorted(k for k, v in expected.items() if block.get(k) != v)
    if wrong:
        raise _mismatch(f"refit/{variant}: the checkpoint's training.ablation differs from this run in {', '.join(wrong)}.")
    return member["weights_sha256"], str(manifest.get("created_at"))


def frozen_set_bytes(document: dict[str, Any]) -> bytes:
    """The canonical bytes of a frozen set: sorted keys, indent 2, a trailing newline (same inputs, same bytes)."""
    return (json.dumps(document, indent=2, sort_keys=True, allow_nan=False) + "\n").encode("utf-8")


def _write_atomic_bytes(path: Path, data: bytes) -> None:
    tmp = path.with_name(path.name + f".tmp{os.getpid()}")
    try:
        tmp.write_bytes(data)
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def write_frozen_set(directory: Path, document: dict[str, Any]) -> tuple[str, bool]:
    """Write ``frozen_set.json`` and ``frozen_set.json.sha256`` into ``directory``; ``(sha256, written)``.

    The registry privacy profile runs first (no identifier, no path). An existing frozen set is never replaced by different
    bytes (exit 3 ``frozen_set_mismatch``); identical bytes are an idempotent no-op.
    """
    try:
        assert_public_payload_clean(document)
    except PrivacyLeakError as exc:
        message = f"{FROZEN_SET_FILE} would carry an identifier or a path."
        raise CliError(
            EXIT_TEST_REFUSED, message,
            {"error": "identifier_in_output", "file": FROZEN_SET_FILE, "n_findings": len(exc.findings), "message": message},
        ) from None
    data = frozen_set_bytes(document)
    digest = hashlib.sha256(data).hexdigest()
    path, sidecar = directory / FROZEN_SET_FILE, directory / f"{FROZEN_SET_FILE}.sha256"
    line = f"{digest}  {FROZEN_SET_FILE}\n".encode("ascii")
    if path.exists() and path.read_bytes() != data:
        raise _mismatch("A frozen set already exists with other contents; it is never overwritten.")
    if sidecar.exists() and sidecar.read_bytes() != line:
        raise _mismatch("The frozen set's sha256 sidecar does not match its contents.")
    directory.mkdir(parents=True, exist_ok=True)
    written = not path.exists()
    if written:
        _write_atomic_bytes(path, data)
    if not sidecar.exists():
        _write_atomic_bytes(sidecar, line)
    return digest, written


def run_freeze_stage(abl_cfg: dict[str, Any], cfg_path: Path | str, args: argparse.Namespace, run_dir: Path) -> int:
    """FUS-04 / R-29: write ``refit/frozen_set.json`` (``refit-set/1.0``), the set of registered checkpoints Phase 16 tests.

    Run it only AFTER the user-approved registrations (D-38). It checks, exit 3 ``frozen_set_mismatch`` otherwise, that every
    V1-V5 registry entry exists with a ``checkpoint.json`` ``weights_sha256`` equal (all 64 hex) to its refit checkpoint's and
    that the V0 entry equals ``run_manifest.v0_reference``; it re-reads the held-out lock under the ``test_set_sha256`` key
    and exits 4 when the count is not 0. The deployed variant comes from the pre-registered protocol, never from results.
    The file carries registry and run references only (no absolute path) and is a pure function of its inputs, so a rewrite
    gives identical bytes; ``created_at`` is the newest refit-run manifest timestamp, not the wall clock.
    """
    cfg_path = Path(cfg_path).resolve()
    if args.variants is not None:
        raise _fail(EXIT_CONFIG, "config_invalid", "--stage freeze freezes the whole set; it takes no --variants.")
    prior = _load_prior_manifest(run_dir)
    if prior is None:
        raise _fail(EXIT_CONFIG, "config_invalid", "--resume: the run has no run_manifest.json; run --stage cv first.")
    overrides = _read_overrides(prior)
    device = args.device or overrides.get("device") or "cpu"
    _, pf = _run_preflight(abl_cfg, cfg_path, stage="freeze", device=device)  # (h) lock count 0 (exit 4), (i) pipeline 1.1.0
    inputs, protocol = pf.inputs, pf.protocol
    _check_resume_copies(run_dir, cfg_path.read_bytes(), inputs.protocol_bytes)
    if prior.get("status") != "completed":
        raise _fail(
            EXIT_CONFIG, "incomplete_run",
            f"The ablation run is not complete (manifest status {prior.get('status')!r}); finish --stage cv first.",
        )
    lock_before = cv_common.lock_status(inputs)  # the lock under test_set_sha256: legacy key -> 3, a non-zero count -> 4
    reference = prior.get("v0_reference")
    if not isinstance(reference, dict) or not _is_sha(reference.get("weights_sha256")) or not reference.get("model_id"):
        raise _fail(EXIT_CONFIG, "incomplete_run", "The run manifest has no v0_reference; run --stage cv first.")

    v0 = _registered(reference["model_id"], reference["weights_sha256"], "V0", card=False)
    members: dict[str, Any] = {"V0": {**v0, "source": "registered_phase7"}}
    created: list[str] = []
    for variant in _refit_set(abl_cfg):
        model_id = abl_cfg["variants"][variant]["refit_model_id"]
        weights, stamp = _refit_checkpoint_facts(variant, run_dir / REFIT_DIR / variant, model_id, run_dir, inputs)
        created.append(stamp)
        members[variant] = {
            **_registered(model_id, weights, variant, card=True),
            "source": "registered_phase9", "refit_run_ref": f"run:{REFIT_DIR}/{variant}",
        }
    deployed = protocol["deployed_variant"]
    if deployed not in members:
        raise _mismatch("The protocol's deployed_variant is not a member of the refit set.")
    document = {
        "schema": FROZEN_SET_SCHEMA,
        "task_id": inputs.task.task_id,
        "cv_split_sha256": inputs.split_sha256,
        "test_set_sha256": inputs.split.test_set_sha256,
        "eval_protocol_sha256": inputs.protocol_sha256,
        "ablation_run_id": run_dir.name,
        "created_at": max(created) if created else str(prior.get("created_at")),
        "deployed_variant": deployed,
        "deployed_model_id": members[deployed]["model_id"],
        "frozen": True,
        "variants": members,
    }
    cv_common.final_scan(run_dir, inputs)  # test ids / identifiers anywhere in the run directory -> exit 4, before the set exists
    digest, written = write_frozen_set(run_dir / REFIT_DIR, document)
    changed = cv_common.lock_changed(lock_before, cv_common.read_lock(inputs))
    update_run_manifest(run_dir, freeze={
        "file": f"{REFIT_DIR}/{FROZEN_SET_FILE}", "sha256": digest, "deployed_variant": deployed,
        "n_members": len(members), "test_set_sha256": inputs.split.test_set_sha256,
    })
    if changed:
        cv_common.raise_lock_changed()
    print(json.dumps({
        "run_id": run_dir.name,
        "run_dir": relative_to_repo(run_dir),
        "honesty_level": inputs.honesty_level,
        "stage": "freeze",
        "frozen_set": f"{REFIT_DIR}/{FROZEN_SET_FILE}",
        "sha256": digest,
        "written": written,
        "deployed_variant": deployed,
        "deployed_model_id": document["deployed_model_id"],
        "test_set_sha256": inputs.split.test_set_sha256,
        "members": {v: m["model_id"] for v, m in members.items()},
        "test_ids_absent": True,
        "resolved_paths": resolved_paths_summary(run_dir=run_dir, gpu_lock=gpu_lock_path()),
    }, indent=2))
    return EXIT_OK


# --------------------------------------------------------------------------- --estimate (D-29, D-40)
def _unit_counts(abl_cfg: dict[str, Any], pf: SimpleNamespace) -> dict[str, Any]:
    """The units of the whole ablation as planned: CV units of every variant, sensitivity units, one refit per
    dual-path variant (V0 is the registered Phase 7 model and is not refit)."""
    cv = unit_plan(abl_cfg, pf.inputs, enabled_variants(abl_cfg))
    sens = unit_plan(abl_cfg, pf.sensitivity, sensitivity_variants(abl_cfg), scheme="sensitivity")
    return {
        "cv": len(cv),
        "v0_cv": sum(1 for u in cv if u["variant"] == "V0"),
        "sensitivity": len(sens),
        "sensitivity_repeat_0": sum(1 for u in sens if u["repeat"] < 1),
        "refit": len([v for v in enabled_variants(abl_cfg) if v != "V0"]),
    }


def _probe_epoch_seconds(vr: _VariantRun, spec: Any, ctx: Any, probe_dir: Path) -> float:
    """Median epoch seconds of a throw-away PROBE_EPOCHS-epoch run of ``spec`` through ``run_cv_unit`` (D-29)."""
    config = ctx.training_config
    probe_ctx = dataclasses.replace(
        ctx, training_config=dataclasses.replace(config, epochs=min(PROBE_EPOCHS, config.epochs))
    )
    probe_spec = dataclasses.replace(spec, unit_dir=probe_dir)
    try:
        result = run_cv_unit(probe_spec, probe_ctx, log=_unit_log)
    except TrainingDivergedError:
        raise _fail(EXIT_ITEMS_FAILED, "training_diverged", "The device probe diverged; no estimate was made.") from None
    if result.epoch_seconds is not None:
        return float(result.epoch_seconds)
    return float(result.unit_seconds) / max(1, len(result.report.get("history") or [1]))


def run_estimate(abl_cfg: dict[str, Any], cfg_path: Path | str, args: argparse.Namespace, run_dir: Path) -> int:
    """``--estimate``: decide the device once, train V4 r0f0 as a real kept unit and project the whole ablation (D-29, D-40).

    The device is cpu when its 3-epoch epoch time is <= 1.5 x the cuda one (cuda unavailable, or its lease disabled by
    the config: cpu with ``cuda_epoch_s`` null); ``--device`` skips the decision and measures that device only. The unit
    is kept under ``variants/V4``, so ``--stage cv --resume`` of this run skips it. A projection above
    ``budget.max_projected_hours`` records the D-40 run-level overrides (never a config edit); one that still exceeds
    72 h stops with exit 2 ``budget_exceeded``. Everything is written to ``estimate.json`` and the run manifest.
    """
    cfg_path = Path(cfg_path).resolve()
    cfg_bytes = cfg_path.read_bytes()
    cfg_sha256 = hashlib.sha256(cfg_bytes).hexdigest()
    run_id = run_dir.name
    if ESTIMATE_VARIANT not in enabled_variants(abl_cfg):
        raise _fail(EXIT_CONFIG, "config_invalid", f"--estimate costs every unit as {ESTIMATE_VARIANT}, which is not enabled.")
    explicit = args.device
    checklist, pf = _run_preflight(abl_cfg, cfg_path, stage="cv", device=explicit or "cpu")
    inputs = pf.inputs
    lease_cfg = cv_common.lease_settings(args, abl_cfg)
    lr = cv_common.protocol_learning_rate(inputs)
    probe_cuda = explicit != "cpu" and lease_cfg[0] != "off" and (explicit == "cuda" or _cuda_available())
    session_device = "cuda" if probe_cuda else (explicit or "cpu")
    _validate_lease(lease_cfg, session_device)

    with cv_common.runtime_errors():
        base, vruns = _build_variants(
            abl_cfg, cfg_path, pf, device=explicit or "cpu", variants=[ESTIMATE_VARIANT], run_dir=run_dir,
            run_id=run_id, lr=lr,
        )
    plan = unit_plan(abl_cfg, inputs, [ESTIMATE_VARIANT])
    _check_pairing(vruns, plan, lr)
    vr = vruns[ESTIMATE_VARIANT]
    cv_common.check_no_test_ids(vr.specs, inputs)
    _check_pins(vr)
    lock_before = cv_common.lock_status(inputs)
    counts = _unit_counts(abl_cfg, pf)
    spec = vr.specs_by_key[(0, 0)]

    _create_run_dir(run_dir, cfg_bytes, inputs.protocol_bytes)
    _write_variant_files(run_dir, vruns, inputs.protocol_bytes)
    probe_root = run_dir / "estimate_probe"
    cpu_epoch_s: float | None = None
    cuda_epoch_s: float | None = None
    started = time.monotonic()
    try:
        with cv_common.runtime_errors(), _session_for(
            _with_device(base, session_device), lease_cfg, "ablation_estimate", created_run_dir=run_dir
        ) as session:
            lease = session.lease
            if explicit != "cuda":
                cpu_epoch_s = _probe_epoch_seconds(
                    vr, spec, dataclasses.replace(_with_device(vr.ctx, "cpu"), lease=lease), probe_root / "cpu"
                )
            if probe_cuda:
                cuda_epoch_s = _probe_epoch_seconds(
                    vr, spec, dataclasses.replace(_with_device(vr.ctx, "cuda"), lease=lease), probe_root / "cuda"
                )
            if explicit is not None:
                device = explicit
            else:
                device = "cpu" if cuda_epoch_s is None or cpu_epoch_s <= CPU_PREFERENCE_RATIO * cuda_epoch_s else "cuda"
            if device == "cuda" and not probe_cuda:
                raise _fail(EXIT_CONFIG, "config_invalid", "The decided device needs the GPU lease, which is disabled.")
            outcome, detail = _train_one(vr, spec, dataclasses.replace(_with_device(vr.ctx, device), lease=lease), run_dir)
            lease_summary = session.summary()
            hold_s = time.monotonic() - started
    finally:
        shutil.rmtree(probe_root, ignore_errors=True)
    if outcome != "done":
        raise _fail(
            EXIT_ITEMS_FAILED, "training_diverged", f"The estimate unit ({ESTIMATE_VARIANT} repeat 0 fold 0) diverged.",
            stage=detail.stage,
        )

    unit_seconds = float(detail.unit_seconds)
    budget = float(abl_cfg["budget"]["max_projected_hours"])
    units_total = counts["cv"] + counts["sensitivity"] + counts["refit"]
    projected = units_total * unit_seconds / 3600.0
    overrides: dict[str, Any] = {"device": device, "cpu_epoch_s": cpu_epoch_s, "cuda_epoch_s": cuda_epoch_s}
    deviations: list[dict[str, Any]] = []
    units_after, hours_after, result = units_total, projected, "within_budget"
    if projected > budget:
        overrides.update({"v0_source": "import", "sensitivity_repeats": 1})
        units_after = (
            units_total - counts["v0_cv"] - (counts["sensitivity"] - counts["sensitivity_repeat_0"])
        )
        hours_after = units_after * unit_seconds / 3600.0
        result = "overrides_applied"
        for name, value in (("v0_source", "import"), ("sensitivity_repeats", 1)):
            deviations.append({
                "kind": "budget_override", "decision": "D-40", "override": name, "value": value,
                "projected_hours": round(projected, 6), "max_projected_hours": budget,
                "message": f"The projection exceeds the budget; {name} is a run-level override, not a config edit.",
            })
    exceeded = hours_after > HARD_STOP_HOURS
    if exceeded:
        result = "budget_exceeded"
    estimate = {
        "schema": ESTIMATE_SCHEMA,
        "device": device,
        "cpu_epoch_s": cpu_epoch_s,
        "cuda_epoch_s": cuda_epoch_s,
        "unit_seconds": unit_seconds,
        "units_total": units_total,
        "projected_hours": projected,
        "units": {k: counts[k] for k in ("cv", "sensitivity", "refit")},
        "max_projected_hours": budget,
        "hard_stop_hours": HARD_STOP_HOURS,
        "result": result,
        "overrides": {k: v for k, v in overrides.items() if k in ("v0_source", "sensitivity_repeats")},
        "units_total_after_overrides": units_after,
        "projected_hours_after_overrides": hours_after,
        "basis": f"{ESTIMATE_VARIANT} repeat 0 fold 0 kept as a real unit; every unit is costed as {ESTIMATE_VARIANT}",
    }
    _write_json_atomic(run_dir / ESTIMATE_FILE, estimate)

    lock_after = cv_common.read_lock(inputs)
    changed = cv_common.lock_changed(lock_before, lock_after)
    lease_blk = cv_common.lease_block(lease_summary, hold_s)
    status = "refused_test_lock" if changed else ("budget_exceeded" if exceeded else "estimated")
    _write_top_manifest(
        run_dir, run_id, cfg_path, cfg_sha256, pf, checklist, None, status=status, overrides=overrides,
        deviations=deviations, lease_blk=lease_blk, lock_blk=cv_common.lock_block(lock_before, lock_after),
        extra={"stage": "estimate", "estimate": {k: estimate[k] for k in ("device", "unit_seconds", "units_total", "projected_hours", "result")}},
    )
    _finish_checks(run_dir, vruns, pf, [], changed)
    if exceeded:
        message = (
            f"The projection stays above {HARD_STOP_HOURS:g} h after the D-40 reductions; "
            "the user decides before any further unit."
        )
        raise _fail(
            EXIT_CONFIG, "budget_exceeded", message, projected_hours=round(hours_after, 3), hard_stop_hours=HARD_STOP_HOURS
        )
    print(json.dumps({
        "run_id": run_id,
        "run_dir": relative_to_repo(run_dir),
        "honesty_level": inputs.honesty_level,
        "stage": "estimate",
        "estimate": estimate,
        "resolved_paths": resolved_paths_summary(run_dir=run_dir, gpu_lock=gpu_lock_path()),
    }, indent=2))
    return EXIT_OK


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
    ap.add_argument(
        "--estimate", action="store_true",
        help="decide the device once, train V4 r0f0 as a real kept unit and project the hours (D-29, D-40)",
    )
    ap.add_argument(
        "--stage", choices=STAGES, default=None,
        help="stage to run or to preflight (cv, analyze, sensitivity, refit, freeze; 'all' is preflight only)",
    )
    ap.add_argument("--variants", default=None, help="comma list of variants (default: every enabled variant)")
    ap.add_argument("--resume", default=None, metavar="RUN_DIR", help="a run id or a direct child path of the runs dir")
    ap.add_argument("--dry-run", action="store_true", help="preflight, then print the unit plan without training")
    ap.add_argument(
        "--device", choices=("cpu", "cuda"), default=None,
        help="run-level device override (default: the device --estimate recorded for the resumed run, else cpu)",
    )
    # None = "not given on the command line", so the config's ``lease:`` block can apply (cv_common.lease_settings)
    ap.add_argument("--gpu-lease", choices=("auto", "on", "off"), default=None)
    ap.add_argument("--lease-wait-s", type=float, default=None, help="seconds to wait for the GPU lease (default 1800)")
    ap.add_argument("--ollama-host", default=None)
    ap.add_argument("--min-free-vram-gib", type=float, default=None)
    ap.add_argument("--qc-csv", default=None, type=Path, help="slides_qc.csv with the acquisition columns (--stage analyze, sensitivity)")
    # speed-ups for synthetic tests; the defaults are the pre-registered values (n_boot = protocol bootstrap.B, D-20/D-24)
    ap.add_argument("--n-boot", default=None, type=int, help=argparse.SUPPRESS)
    ap.add_argument("--probe-permutations", default=analyze_cv.DEFAULT_PROBE_PERMUTATIONS, type=int, help=argparse.SUPPRESS)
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
    if args.dry_run and args.stage == "refit":  # the E preview needs the CV runs it reads the best epochs from
        if args.resume is None:
            raise _fail(EXIT_CONFIG, "config_invalid", "--stage refit --dry-run needs --resume <RUN> of an analysed --stage cv run.")
        return run_refit_stage(abl_cfg, cfg_path, args, resolve_run_dir(args.resume), preview=True)
    if args.dry_run:
        print(json.dumps(_dry_run(abl_cfg, args, cfg_path), indent=2))
        return EXIT_OK
    if args.estimate and args.stage is not None:
        raise _fail(EXIT_CONFIG, "config_invalid", "Choose --estimate or --stage, not both.")
    if args.estimate:
        if args.resume is not None or args.variants is not None:
            raise _fail(
                EXIT_CONFIG, "config_invalid",
                f"--estimate starts a fresh run and always measures {ESTIMATE_VARIANT}; it takes no --resume or --variants.",
            )
        run_dir, _, _ = _run_target(_sha256(cfg_path), args)
        return run_estimate(abl_cfg, cfg_path, args, run_dir)
    if args.stage == "cv":
        run_dir, _, _ = _run_target(_sha256(cfg_path), args)
        return run_cv_stage(abl_cfg, cfg_path, args, run_dir)
    if args.stage == "analyze":
        if args.resume is None:
            raise _fail(EXIT_CONFIG, "config_invalid", "--stage analyze needs --resume <RUN> of a completed --stage cv run.")
        return run_analyze_stage(abl_cfg, cfg_path, args, resolve_run_dir(args.resume))
    if args.stage == "sensitivity":
        if args.resume is None:
            raise _fail(EXIT_CONFIG, "config_invalid", "--stage sensitivity needs --resume <RUN> of an analysed --stage cv run.")
        return run_sensitivity_stage(abl_cfg, cfg_path, args, resolve_run_dir(args.resume))
    if args.stage == "refit":
        if args.resume is None:
            raise _fail(EXIT_CONFIG, "config_invalid", "--stage refit needs --resume <RUN> of an analysed --stage cv run.")
        return run_refit_stage(abl_cfg, cfg_path, args, resolve_run_dir(args.resume))
    if args.stage == "freeze":
        if args.resume is None:
            raise _fail(EXIT_CONFIG, "config_invalid", "--stage freeze needs --resume <RUN> of a refit and registered ablation run.")
        return run_freeze_stage(abl_cfg, cfg_path, args, resolve_run_dir(args.resume))
    if args.stage is not None:
        raise _fail(
            EXIT_CONFIG, "config_invalid",
            f"--stage {args.stage} is not available: run the stages one at a time (cv, analyze, sensitivity, refit, and freeze "
            "after the user-approved registrations).",
        )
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
