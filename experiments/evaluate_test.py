"""The held-out test evaluation CLI of Phase 16 (EVV-01; D-03, D-07, D-09, D-10, D-27, D-29, D-38, D-40).

One command runs the single unlock of the held-out test as separate stages (D-09)::

    preflight -> seed-refits -> freeze -> run (unlock) -> attention

This module currently holds the CLI contract, the committed-plan loader, the held-out input loader, the whole
``preflight`` stage (16-11 and 16-13) and the two stages that complete the access set before the unlock (16-15):
``seed-refits`` (the two auxiliary V4 refits on the development data only, D-08) and ``freeze`` (the hashed
``test/test_access_set.json``, D-06; it never touches the lock). Both need ``--run-dir`` of a run with a passing
preflight. The later stages extend :data:`STAGES`, :data:`STAGE_FLAGS` and the ``--stage`` choices of :func:`build_parser`.

Run::

    python experiments/evaluate_test.py --config experiments/configs/heldout_eval.yaml --stage preflight

``--config`` is the frozen evaluation plan (``kind: vision_heldout``, D-10). A relative ``--config`` resolves against
:func:`wsi_ai.runtime.paths.repo_root`, never the working directory. ``--run-dir`` is a run id or a direct child of the
experiments runs directory (anything else exits 2 ``run_dir_outside_runs``); ``preflight`` without it creates
``<YYYYMMDD-HHMM>_heldout_<plan-sha8>``. ``--allow-synthetic-fixture`` is for tests only: it forces ``SYNTHETIC-TESTED`` and
refuses to run (exit 2) unless the resolved lock directory and runs directory lie outside the source checkout's ``data/``
and ``experiments/runs/``. It never skips the plan git check.

The preflight is READ-ONLY with respect to the held-out test (D-07, RESEARCH Pattern 2): it reads the lock only through
``TestLock.access_count()``, never calls ``acquire``, never creates the lock file, never scores a model on a test slide and
never reads a test embedding. It checks, in this order: the plan is tracked and clean in git, the plan agrees with the frozen
protocol, the split provenance, the test identity (set sha, label CSV, sites, one slide per patient), the frozen set, the
lock state and the D-38 gates, then (16-13) the access-set members and their registry aliases (D-05), leakage from each
member's recorded provenance (D-03), the test-cache coverage of every encoder (D-11, ``preflight_coverage.json``), the
prior peeks (D-04), the output sanitisation dry run (D-14), the app/evaluation parity gate on a development slide (D-13,
``parity.json``) and the recipe dry check of every pre-registered randomisation stage (D-23). Every result goes to
``preflight.json``; ``--device cuda`` runs the parity gate and the recipe check under ``gpu_session`` (R-26).

Exit codes follow the shared table of every Phase 5-9 and 16 CLI (07 D-05; D-40 lists the reason codes). Every failure
leaves through :func:`_fail`: one JSON line on stderr ``{"error": <reason>, "reason", "message", "exit_code"}``.

====  ==============================================================================================================
exit  reason codes
====  ==============================================================================================================
0     ok
2     ``config_invalid``, ``run_dir_outside_runs``, ``outputs_exist_without_rerun``, ``frozen_set_missing``,
      ``synthetic_run_refused``
3     ``split_sha_mismatch``, ``test_set_sha_mismatch``, ``plan_uncommitted``, ``plan_protocol_mismatch``,
      ``frozen_set_mismatch``, ``parity_failed``, ``leakage_detected``, ``sanitisation_failed``
4     ``test_lock_count_nonzero``, ``first_access_requires_confirmation``, ``new_test_access_requires_reason``,
      ``reason_too_short``, ``attention_before_unlock``, ``synthetic_member_in_real_run``, ``no_recorded_access``
5     ``gpu_busy`` (lease or headroom failure with ``--device cuda``; never a CPU fallback)
6     ``missing_test_features``, ``misaligned_features``, ``slide_set_mismatch``
====  ==============================================================================================================

(Exit 7 and 8 belong to ``update_model_card.py``.) stdout ends with the line of
:func:`wsi_ai.evaluation.test_lock.access_count_line`; the summary JSON on stdout lists absolute resolved paths while every
file in the run directory holds repo-relative paths only (D-27, D-40).
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import math
import os
import sys
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Any

import cv_common
import numpy as np
import run_ablation
import torch
import yaml
from cv_common import (
    EXIT_CONFIG,
    EXIT_GPU_BUSY,
    EXIT_INTEGRITY,
    EXIT_MISSING_FEATURES,
    EXIT_OK,
    EXIT_TEST_REFUSED,
    CliError,
)
from wsi_ai import privacy
from wsi_ai.datasets.cohort_batch import is_real_cohort, verify_cohort_features
from wsi_ai.evaluation.attention_checks import CASCADE_STAGES
from wsi_ai.evaluation.run_manifest import (
    RunManifestError,
    load_run_manifest,
    make_run_id,
    update_run_manifest,
    write_run_manifest,
)
from wsi_ai.evaluation.test_lock import TestLock, access_count_line, subject_sha256
from wsi_ai.features.extractor import FeatureExtractionConfig
from wsi_ai.inference import batch_predict
from wsi_ai.inference.attention_probes import attention_for_bag, randomize_cascade
from wsi_ai.inference.batch_predict import (
    BagResolutionError,
    predict_member,
    resolve_member_bags,
)
from wsi_ai.inference.pipeline import SlideInferenceRequest, run_slide_inference
from wsi_ai.inference.results import compute_inference_id, list_inference_results
from wsi_ai.models.checkpoint import (
    CHECKPOINT_JSON,
    MODEL_ID_PATTERN,
    PROVENANCE_TRAINED,
    CheckpointContract,
    CheckpointError,
    load_checkpoint,
    read_contract,
)
from wsi_ai.models.model_registry import ModelRegistry
from wsi_ai.runtime.device import ResolvedDevice, resolve_device
from wsi_ai.runtime.gpu_lease import GpuBusyError
from wsi_ai.runtime.gpu_session import GPU_BUSY_EXIT_CODE, gpu_session
from wsi_ai.runtime.paths import (
    PathConfigError,
    RunDirError,
    assert_no_absolute_paths,
    encoder_weights_dir,
    eval_locks_dir,
    experiments_runs_dir,
    models_dir,
    processed_dir,
    raw_data_dir,
    relative_to_repo,
    resolve_run_dir,
    resolved_paths_summary,
)
from wsi_ai.tasks.cv_freeze import FrozenSplitIntegrityError, extraction_pins
from wsi_ai.tasks.labels import (
    LabeledDataset,
    LabelValidationError,
    load_labeled_dataset,
)
from wsi_ai.tasks.splits import (
    CrossValidationSplit,
    CVSplitError,
    load_cv_split,
    test_set_sha256,
)
from wsi_ai.tasks.task_config import TaskConfig, TaskConfigError, load_task_config

RUN_KIND = "heldout"
PLAN_KIND = "vision_heldout"
PLAN_VERSION = 1
#: D-09 order. 16-15 added ``seed-refits`` and ``freeze``; 16-17 adds ``run`` and 16-21 ``attention``; each extends this
#: tuple, STAGE_FLAGS and the ``--stage`` choices of :func:`build_parser`.
STAGES = ("preflight", "seed-refits", "freeze")
PREFLIGHT_SCHEMA = "heldout-preflight/1.0"
PREFLIGHT_FILE = "preflight.json"
PREFLIGHT_LABEL = "preflight check; no held-out result exists yet"
DEFAULT_LEASE_TIMEOUT_S = 600.0
DEVICES = ("cpu", "cuda")
H2_COMPARATOR_TOKEN = "from_phase9_h2_comparator"
FROZEN_SET_SCHEMA = "refit-set/1.0"
GATE_NAMES = ("frozen_set", "registrations_v1_v5", "deployed_v4", "split_and_v0", "phase8_test_caches")
COVERAGE_SCHEMA = "heldout-preflight-coverage/1.0"
COVERAGE_FILE = "preflight_coverage.json"
PARITY_FILE = "parity.json"
ACCESS_SET_SCHEMA = "heldout-access-set/1.0"
ACCESS_SET_FILE = "test/test_access_set.json"
SEED_REFIT_SCHEMA = "heldout-seed-refit/1.0"
SEED_REFIT_FILE = "seed_refit.json"
SEED_REFIT_ROOT = "aux/seed_refits"
SEED_SKIP_MESSAGE = "seed stability not run; fold stability only"
#: Manifest keys a stage rewrite carries forward from the prior manifest (the stages rewrite ``run_manifest.json`` whole).
_CARRIED_MANIFEST_KEYS = (
    "plan_git_check", "test_lock", "device", "prior_test_inferences", "seed_refits", "evv02_partial", "freeze",
)
RECIPE_SCHEME = (
    "Phase 10 library scheme (D-23 as amended 2026-10-19): cumulative stages, seed + stage index per stage, "
    "each stage resets its own module.modules(); one instantiation per (variant, stage) on the development parity slide"
)

#: D-40 reason code -> exit code (exit 7 and 8 belong to ``update_model_card.py``).
REASON_EXIT: dict[str, int] = {
    **dict.fromkeys(
        ("config_invalid", "run_dir_outside_runs", "outputs_exist_without_rerun", "frozen_set_missing",
         "synthetic_run_refused"), 2),
    **dict.fromkeys(
        ("split_sha_mismatch", "test_set_sha_mismatch", "plan_uncommitted", "plan_protocol_mismatch",
         "frozen_set_mismatch", "parity_failed", "leakage_detected", "sanitisation_failed"), 3),
    **dict.fromkeys(
        ("test_lock_count_nonzero", "first_access_requires_confirmation", "new_test_access_requires_reason",
         "reason_too_short", "attention_before_unlock", "synthetic_member_in_real_run", "no_recorded_access"), 4),
    "gpu_busy": 5,
    **dict.fromkeys(("missing_test_features", "misaligned_features", "slide_set_mismatch"), 6),
}

#: Flags each stage takes beyond ``--config`` and ``--stage``; a flag used with a stage that does not take it exits 2.
STAGE_FLAGS: dict[str, frozenset[str]] = {
    "preflight": frozenset({"run_dir", "device", "lease_timeout", "allow_synthetic_fixture"}),
    "seed-refits": frozenset({"run_dir", "device", "lease_timeout", "allow_synthetic_fixture"}),
    "freeze": frozenset({"run_dir", "allow_synthetic_fixture"}),
}
_FLAG_OPTIONS = {
    "run_dir": "--run-dir", "confirm_unlock": "--confirm-unlock", "new_test_access": "--new-test-access",
    "reason": "--reason", "rerun": "--rerun", "device": "--device", "lease_timeout": "--lease-timeout",
    "allow_synthetic_fixture": "--allow-synthetic-fixture",
}
#: Reasons of a usage error: nothing was read yet, so no lock count is peeked for the closing stdout line.
_USAGE_REASONS = frozenset({"config_invalid", "run_dir_outside_runs", "synthetic_run_refused"})

_PLAN_REQUIRED = (
    "plan_version", "kind", "task_id", "task_config", "eval_protocol", "eval_protocol_sha256", "cv_split",
    "cv_split_sha256", "test_set_sha256", "qc_csv", "ablation_run_id", "ablation_frozen_set_sha256", "members",
    "inference", "metrics", "calibration", "strata", "comparisons", "attention", "shortcut_review_trigger",
)
_PLAN_SHA_KEYS = ("eval_protocol_sha256", "cv_split_sha256", "test_set_sha256", "ablation_frozen_set_sha256")
_SHA_CHARS = frozenset("0123456789abcdef")


# --------------------------------------------------------------------------- errors
def _fail(code: int, reason: str, message: str, **extra: Any) -> CliError:
    """A tabled failure with the D-40 stderr shape ``{error, reason, message}`` (plus ``exit_code`` and context)."""
    return CliError(
        code, message, {"error": reason, "reason": reason, "message": message, "exit_code": code, **extra}
    )


def _config_error(message: str) -> CliError:
    return _fail(EXIT_CONFIG, "config_invalid", message)


def _is_sha(value: Any) -> bool:
    return isinstance(value, str) and len(value) == 64 and set(value) <= _SHA_CHARS


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _short(sha: Any) -> str:
    """The 12-hex prefix used in messages and items (never a full sha, never an identifier)."""
    return str(sha)[:12]


def _now_iso() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _sidecar_sha(path: Path) -> str | None:
    """The sha recorded in ``<path>.sha256`` (first field), or ``None`` when the sidecar is missing or empty."""
    sidecar = path.with_name(path.name + ".sha256")
    try:
        fields = sidecar.read_text(encoding="utf-8").split()
    except OSError:
        return None
    return fields[0] if fields else None


def _read_json_file(path: Path) -> Any:
    return json.loads(path.read_bytes().decode("utf-8"))


# --------------------------------------------------------------------------- the plan (D-10)
def _plan_mapping(plan: dict[str, Any], key: str) -> dict[str, Any]:
    value = plan.get(key)
    if not isinstance(value, dict):
        raise _config_error(f"The plan key '{key}' must be a mapping.")
    return value


def _validate_plan(plan: Any) -> dict[str, Any]:
    """The D-10 structure: required keys, ``kind``, ``plan_version``, 64-hex pins and the blocks the preflight reads."""
    if not isinstance(plan, dict):
        raise _config_error("The held-out plan must be a mapping.")
    missing = [key for key in _PLAN_REQUIRED if key not in plan]
    if missing:
        raise _config_error(f"The held-out plan is missing {missing}.")
    if plan["kind"] != PLAN_KIND:
        raise _config_error(f"The plan kind must be '{PLAN_KIND}'.")
    if plan["plan_version"] != PLAN_VERSION or isinstance(plan["plan_version"], bool):
        raise _config_error(f"The plan_version must be {PLAN_VERSION}.")
    for key in ("task_id", "task_config", "eval_protocol", "cv_split", "qc_csv", "ablation_run_id"):
        if not isinstance(plan[key], str) or not plan[key].strip():
            raise _config_error(f"The plan key '{key}' must be a non-empty string.")
    for key in _PLAN_SHA_KEYS:
        if not _is_sha(plan[key]):
            raise _config_error(f"The plan pin '{key}' must be 64 lowercase hex characters.")
    members = _plan_mapping(plan, "members")
    if not isinstance(members.get("frozen_variants"), list) or not members["frozen_variants"]:
        raise _config_error("The plan members.frozen_variants must be a non-empty list.")
    if not isinstance(members.get("deployed_model_id"), str) or not members["deployed_model_id"]:
        raise _config_error("The plan members.deployed_model_id must be a non-empty string.")
    inference = _plan_mapping(plan, "inference")
    if inference.get("device") not in DEVICES:
        raise _config_error(f"The plan inference.device must be one of {list(DEVICES)}.")
    metrics = _plan_mapping(plan, "metrics")
    bootstrap = metrics.get("bootstrap")
    if not isinstance(bootstrap, dict) or not {"B", "seed", "ci"} <= set(bootstrap):
        raise _config_error("The plan metrics.bootstrap needs B, seed and ci.")
    if "wilson_alpha" not in metrics or not isinstance(metrics.get("ece_bins"), dict):
        raise _config_error("The plan metrics needs wilson_alpha and an ece_bins mapping.")
    calibration = _plan_mapping(plan, "calibration")
    if not isinstance(calibration.get("fit_on_test"), bool):
        raise _config_error("The plan calibration.fit_on_test must be a boolean.")
    comparisons = _plan_mapping(plan, "comparisons")
    pairs = comparisons.get("pairs")
    if not isinstance(pairs, list) or not all(
        isinstance(p, dict) and {"id", "a", "b"} <= set(p) for p in pairs
    ):
        raise _config_error("The plan comparisons.pairs must be a list of {id, a, b} mappings.")
    return plan


def load_heldout_plan(path: Path | str) -> tuple[dict[str, Any], str]:
    """``(plan, sha256 of the file bytes)`` of a ``kind: vision_heldout`` plan (``yaml.safe_load``, required keys, exit 2).

    File references inside the plan are relative to the plan file (:func:`plan_ref`); data directories are never in the
    plan, they come from :mod:`wsi_ai.runtime.paths`.
    """
    target = Path(path)
    try:
        raw = target.read_bytes()
    except OSError:
        raise _config_error("The held-out plan file cannot be read.") from None
    try:
        plan = yaml.safe_load(raw)
    except yaml.YAMLError:
        raise _config_error("The held-out plan is not valid YAML.") from None
    return _validate_plan(plan), _sha256_bytes(raw)


def plan_ref(plan_path: Path | str, value: str) -> Path:
    """A file reference inside the plan: relative to the plan file (the ``train_mil.py`` convention)."""
    return cv_common.resolve_ref(plan_path, value)


def plan_protocol_problems(plan: dict[str, Any], protocol: dict[str, Any]) -> list[str]:
    """Keys on which the plan disagrees with the frozen protocol (RESEARCH C10 mapping); ``[]`` when they agree.

    ``plan.metrics.bootstrap.{B, seed}`` = ``protocol.bootstrap.{B, seed}``; ``plan.metrics.bootstrap.ci`` =
    ``protocol.bootstrap.method``; ``plan.metrics.wilson_alpha`` = ``protocol.alpha``; ``plan.metrics.ece_bins`` =
    ``protocol.ece_bins``; ``plan.calibration.fit_on_test`` = NOT ``protocol.calibration.never_fit_on_test``;
    T-H1 / T-H3 = protocol H1 / H3 (``a``, ``b``); T-H2 ``a`` = protocol H2 ``a`` and its ``b`` stays the token resolved
    from the Phase 9 comparison file; T-D1 / T-D2 = ``protocol.hypotheses.descriptive`` (in order).
    """
    problems: list[str] = []
    metrics = plan["metrics"]
    boot, pboot = metrics["bootstrap"], protocol.get("bootstrap") or {}
    for key in ("B", "seed"):
        if boot.get(key) != pboot.get(key):
            problems.append(f"metrics.bootstrap.{key}")
    if boot.get("ci") != pboot.get("method"):
        problems.append("metrics.bootstrap.ci")
    if metrics.get("wilson_alpha") != protocol.get("alpha"):
        problems.append("metrics.wilson_alpha")
    if metrics.get("ece_bins") != protocol.get("ece_bins"):
        problems.append("metrics.ece_bins")
    never_fit = (protocol.get("calibration") or {}).get("never_fit_on_test")
    if plan["calibration"]["fit_on_test"] != (not never_fit):
        problems.append("calibration.fit_on_test")

    pairs = {p["id"]: p for p in plan["comparisons"]["pairs"]}
    hypotheses = protocol.get("hypotheses") or {}
    descriptive = hypotheses.get("descriptive") if isinstance(hypotheses.get("descriptive"), list) else []
    expected: dict[str, tuple[Any, Any]] = {}
    for pair_id, name in (("T-H1", "H1"), ("T-H3", "H3")):
        hyp = hypotheses.get(name) if isinstance(hypotheses.get(name), dict) else {}
        expected[pair_id] = (hyp.get("a"), hyp.get("b"))
    h2 = hypotheses.get("H2") if isinstance(hypotheses.get("H2"), dict) else {}
    expected["T-H2"] = (h2.get("a"), H2_COMPARATOR_TOKEN)
    for pair_id, index in (("T-D1", 0), ("T-D2", 1)):
        entry = descriptive[index] if index < len(descriptive) and isinstance(descriptive[index], list) else [None, None]
        expected[pair_id] = (entry[0] if len(entry) > 0 else None, entry[1] if len(entry) > 1 else None)
    for pair_id, (a, b) in expected.items():
        pair = pairs.get(pair_id)
        if pair is None or (pair.get("a"), pair.get("b")) != (a, b):
            problems.append(f"comparisons.pairs.{pair_id}")
    return problems


# --------------------------------------------------------------------------- checks that read the plan's files
def _frozen_set_path(plan: dict[str, Any]) -> Path:
    """``<runs dir>/<ablation_run_id>/refit/frozen_set.json``: the Phase 9 frozen set, resolved through the runs dir."""
    run_dir = resolve_run_dir(plan["ablation_run_id"], must_exist=False)
    return run_dir / "refit" / "frozen_set.json"


def _read_frozen_raw(path: Path) -> dict[str, Any] | None:
    """The parsed frozen set for cross-checks; ``None`` when missing or unparseable (the frozen-set check reports it)."""
    try:
        document = _read_json_file(path)
    except (OSError, ValueError):
        return None
    return document if isinstance(document, dict) else None


def check_plan_protocol(plan: dict[str, Any], plan_path: Path) -> dict[str, Any]:
    """Plan/protocol agreement and the protocol sha chain; exit 3 ``plan_protocol_mismatch``.

    The chain compares the plan pin, the sha of the current protocol file and ``frozen_set.eval_protocol_sha256``. It never
    compares the split's embedded protocol sha, which is the v1 sha of the amendment chain (RESEARCH C11).
    """
    protocol_path = plan_ref(plan_path, plan["eval_protocol"])
    try:
        protocol_bytes = protocol_path.read_bytes()
    except OSError:
        raise _config_error("The evaluation protocol file cannot be read.") from None
    protocol_sha = _sha256_bytes(protocol_bytes)
    if protocol_sha != plan["eval_protocol_sha256"]:
        raise _fail(
            EXIT_INTEGRITY, "plan_protocol_mismatch",
            f"The protocol file ({_short(protocol_sha)}) differs from the plan pin ({_short(plan['eval_protocol_sha256'])}).",
        )
    frozen = _read_frozen_raw(_frozen_set_path(plan))
    if frozen is not None and frozen.get("eval_protocol_sha256") != protocol_sha:
        raise _fail(
            EXIT_INTEGRITY, "plan_protocol_mismatch",
            "The frozen set was made under another protocol than the plan pins.",
        )
    try:
        protocol = cv_common.load_frozen_protocol(protocol_path)
    except CliError as exc:
        raise _config_error(str(exc)) from None
    problems = plan_protocol_problems(plan, protocol)
    if problems:
        raise _fail(
            EXIT_INTEGRITY, "plan_protocol_mismatch",
            f"The plan disagrees with the frozen protocol in: {', '.join(problems)}.", keys=problems,
        )
    return {"protocol_sha256": protocol_sha, "protocol_version": protocol.get("protocol_version"), "agrees": True}


def check_split_provenance(plan: dict[str, Any], plan_path: Path) -> dict[str, Any]:
    """Split file and test-set identity from the files alone (D-03); exit 3.

    The split file sha must equal its ``.sha256`` sidecar, the plan pin and ``frozen_set.cv_split_sha256`` (provenance only,
    ``split_sha_mismatch``). The test-set sha recomputed from ``test.slide_ids`` must equal ``test.slide_ids_sha256``, the
    plan pin and ``frozen_set.test_set_sha256`` (the TestLock key, ``test_set_sha_mismatch``).
    """
    split_path = plan_ref(plan_path, plan["cv_split"])
    try:
        raw = split_path.read_bytes()
    except OSError:
        raise _config_error("The frozen CV split cannot be read.") from None
    split_sha = _sha256_bytes(raw)
    frozen = _read_frozen_raw(_frozen_set_path(plan))
    sidecar = _sidecar_sha(split_path)
    if sidecar is None:
        raise _fail(EXIT_INTEGRITY, "split_sha_mismatch", "The frozen split has no readable .sha256 sidecar.")
    for label, expected in (
        ("its .sha256 sidecar", sidecar),
        ("the plan pin", plan["cv_split_sha256"]),
        ("the frozen set", frozen.get("cv_split_sha256") if frozen is not None else split_sha),
    ):
        if split_sha != expected:
            raise _fail(
                EXIT_INTEGRITY, "split_sha_mismatch",
                f"The split file ({_short(split_sha)}) differs from {label} ({_short(expected)}); provenance only.",
            )
    try:
        document = json.loads(raw.decode("utf-8"))
        test_block = document["test"]
        ids = list(test_block["slide_ids"])
        recorded = test_block["slide_ids_sha256"]
    except (UnicodeDecodeError, ValueError, KeyError, TypeError):
        raise _fail(EXIT_INTEGRITY, "split_sha_mismatch", "The frozen split has no usable test block.") from None
    recomputed = test_set_sha256(ids)
    for label, expected in (
        ("test.slide_ids_sha256", recorded),
        ("the plan pin", plan["test_set_sha256"]),
        ("the frozen set", frozen.get("test_set_sha256") if frozen is not None else recomputed),
    ):
        if recomputed != expected:
            raise _fail(
                EXIT_INTEGRITY, "test_set_sha_mismatch",
                f"The test-set sha recomputed from test.slide_ids ({_short(recomputed)}) differs from {label} "
                f"({_short(expected)}).",
            )
    return {"split_sha256": split_sha, "test_set_sha256": recomputed, "n_test": len(ids)}


# --------------------------------------------------------------------------- held-out inputs
@dataclass
class HeldoutInputs:
    """Everything a held-out invocation reads: the verified plan, task, split, registry, protocol and frozen set (C13)."""

    plan: dict[str, Any]
    plan_path: Path
    plan_sha256: str
    task: TaskConfig
    dataset: LabeledDataset
    real: bool
    honesty_level: str
    allow_synthetic_fixture: bool
    split_path: Path
    split_sha256: str
    split: CrossValidationSplit
    split_mapping: dict[str, Any]
    registry_path: Path
    registry_sha256: str
    registry: dict[str, Any]
    extraction_pins: dict[str, str]  # every slide, development AND test (C13)
    dev_ids: list[str]
    test_ids: list[str]
    test_patient_keys: list[str]
    protocol_path: Path
    protocol_sha256: str
    protocol_bytes: bytes
    protocol: dict[str, Any]
    ablation_run_dir: Path
    frozen_set_path: Path
    frozen_set_sha256: str
    frozen_set: dict[str, Any]
    qc_csv_path: Path
    extras: dict[str, Any] = field(default_factory=dict)


def _record(items: list[dict[str, Any]] | None, name: str, detail: Any = None, *, status: str = "pass") -> None:
    if items is not None:
        items.append({"name": name, "status": status, **({} if detail is None else {"detail": detail})})


def _qc_csv_path(plan: dict[str, Any]) -> Path:
    """``qc_csv`` is relative to the raw data directory (``WSI_DATA_DIR``), unlike the other references."""
    path = Path(plan["qc_csv"])
    return path if path.is_absolute() else raw_data_dir() / path


def _check_labels_against_split(dataset: LabeledDataset, test_ids: list[str]) -> dict[str, Any]:
    """Label-CSV side of the test identity (D-03); exit 3 ``leakage_detected``.

    The ``split == test`` rows must equal the split's test ids, the test sites must be disjoint from every development
    site, and the test set must hold one slide per patient (``n_patients == n_slides``, no patient-mean fallback).
    """
    by_id = dataset.by_slide_id()
    label_test = sorted(s.slide_id for s in dataset.samples if s.split == "test")
    if label_test != sorted(test_ids):
        raise _fail(
            EXIT_INTEGRITY, "leakage_detected",
            f"The label CSV marks {len(label_test)} slide(s) as test but the split lists {len(test_ids)}.",
        )
    test_set = set(test_ids)
    dev = [s for s in dataset.samples if s.slide_id not in test_set]
    test = [by_id[sid] for sid in test_ids if sid in by_id]
    if len(test) != len(test_ids):
        raise _fail(EXIT_INTEGRITY, "leakage_detected", "A split test slide is not in the label CSV.")
    test_sites = {s.site_id for s in test}
    if None in test_sites:
        raise _fail(EXIT_INTEGRITY, "leakage_detected", "A test slide has no site_id; site disjointness cannot be proven.")
    shared = test_sites & {s.site_id for s in dev}
    if shared:
        raise _fail(
            EXIT_INTEGRITY, "leakage_detected",
            f"{len(shared)} test site(s) are also development sites.",
        )
    n_patients = len({dataset.patient_group_id(s) for s in test})
    if n_patients != len(test):
        raise _fail(
            EXIT_INTEGRITY, "leakage_detected",
            f"The test set has {len(test)} slide(s) of {n_patients} patient(s); one slide per patient is required.",
        )
    return {"n_test_slides": len(test), "n_test_patients": n_patients, "n_test_sites": len(test_sites),
            "n_dev_sites": len({s.site_id for s in dev if s.site_id is not None})}


def check_frozen_set(
    plan: dict[str, Any], frozen_path: Path, protocol: dict[str, Any], split_sha: str, test_sha: str
) -> tuple[str, dict[str, Any]]:
    """The Phase 9 frozen set against its sidecar, the plan pins and the split (D-38); ``(sha256, document)``.

    A missing file is exit 2 ``frozen_set_missing``; everything else is exit 3 ``frozen_set_mismatch``: the sha must equal
    the sidecar and the plan pin ``ablation_frozen_set_sha256``, the schema and ``frozen`` flag must hold, the variants and
    ``deployed_model_id`` must equal the plan, and the set must name this task, split, test set and protocol.
    """
    if not frozen_path.is_file():
        raise _fail(EXIT_CONFIG, "frozen_set_missing", "The ablation run has no refit/frozen_set.json; run --stage freeze first.")
    sha = _sha256_bytes(frozen_path.read_bytes())
    sidecar = _sidecar_sha(frozen_path)
    if sidecar is None or sha != sidecar:
        raise _fail(EXIT_INTEGRITY, "frozen_set_mismatch", "frozen_set.json differs from its .sha256 sidecar.")
    if sha != plan["ablation_frozen_set_sha256"]:
        raise _fail(
            EXIT_INTEGRITY, "frozen_set_mismatch",
            f"frozen_set.json ({_short(sha)}) differs from the plan pin ({_short(plan['ablation_frozen_set_sha256'])}).",
        )
    document = _read_frozen_raw(frozen_path)
    if document is None or document.get("schema") != FROZEN_SET_SCHEMA or document.get("frozen") is not True:
        raise _fail(EXIT_INTEGRITY, "frozen_set_mismatch", f"frozen_set.json is not a frozen {FROZEN_SET_SCHEMA} file.")
    variants = document.get("variants")
    if not isinstance(variants, dict) or sorted(variants) != sorted(plan["members"]["frozen_variants"]):
        raise _fail(EXIT_INTEGRITY, "frozen_set_mismatch", "The frozen set's variants differ from the plan's frozen_variants.")
    if document.get("deployed_model_id") != plan["members"]["deployed_model_id"]:
        raise _fail(EXIT_INTEGRITY, "frozen_set_mismatch", "The frozen set's deployed_model_id differs from the plan pin.")
    if document.get("deployed_variant") != protocol.get("deployed_variant"):
        raise _fail(EXIT_INTEGRITY, "frozen_set_mismatch", "The frozen set's deployed variant differs from the protocol's.")
    for key, expected in (
        ("task_id", plan["task_id"]), ("cv_split_sha256", split_sha), ("test_set_sha256", test_sha),
        ("eval_protocol_sha256", plan["eval_protocol_sha256"]), ("ablation_run_id", plan["ablation_run_id"]),
    ):
        if document.get(key) != expected:
            raise _fail(EXIT_INTEGRITY, "frozen_set_mismatch", f"The frozen set's {key} differs from the plan and split.")
    return sha, document


def _registered_contract(model_id: str, expected_sha: Any, what: str) -> Any:
    """The registry contract of ``model_id`` whose full ``weights_sha256`` equals ``expected_sha`` (else exit 3)."""
    try:
        contract = read_contract(models_dir() / model_id)
    except (CheckpointError, OSError):
        raise _fail(EXIT_INTEGRITY, "frozen_set_mismatch", f"{what}: no registered checkpoint in the model registry.") from None
    if contract.model_id != model_id or not _is_sha(contract.weights_sha256) or contract.weights_sha256 != expected_sha:
        raise _fail(
            EXIT_INTEGRITY, "frozen_set_mismatch",
            f"{what}: the registered weights differ from the frozen set's ({_short(expected_sha)}).",
        )
    return contract


def real_data_gates(inputs: HeldoutInputs) -> dict[str, dict[str, Any]]:
    """The D-38 real-data gates the freeze and the unlock refuse without; exit 3 ``frozen_set_mismatch`` when one fails.

    ``frozen_set`` (the Phase 9 freeze exists and verified), ``registrations_v1_v5`` (every frozen variant but V0 is
    registered with the frozen weights sha), ``deployed_v4`` (the deployed variant is the protocol's and registered) and
    ``split_and_v0`` (the Phase 7 split verified and V0 registered). ``run_preflight_stage`` adds the fifth gate,
    ``phase8_test_caches`` (N/N test caches on the pinned extraction), from :func:`check_coverage`.
    """
    variants = inputs.frozen_set["variants"]
    gates: dict[str, dict[str, Any]] = {
        "frozen_set": {"status": "pass", "detail": {"sha256_12": _short(inputs.frozen_set_sha256), "n_variants": len(variants)}},
    }
    registered: list[str] = []
    for variant in sorted(variants):
        if variant == "V0":
            continue
        member = variants[variant]
        _registered_contract(member.get("model_id", ""), member.get("weights_sha256"), variant)
        registered.append(variant)
    gates["registrations_v1_v5"] = {"status": "pass", "detail": {"registered": registered}}
    deployed = inputs.frozen_set["deployed_variant"]
    member = variants.get(deployed) or {}
    _registered_contract(inputs.frozen_set["deployed_model_id"], member.get("weights_sha256"), "deployed")
    gates["deployed_v4"] = {"status": "pass", "detail": {"deployed_variant": deployed}}
    v0 = variants.get("V0") or {}
    _registered_contract(v0.get("model_id", ""), v0.get("weights_sha256"), "V0")
    gates["split_and_v0"] = {"status": "pass", "detail": {"split_sha256_12": _short(inputs.split_sha256), "v0_registered": True}}
    return gates


def _load_registry(plan: dict[str, Any], run_dir: Path, split_mapping: dict[str, Any]) -> tuple[Path, str, dict[str, Any]]:
    """The cohort-extraction registry named by the ablation run manifest, checked against the split's pins (C13)."""
    try:
        manifest = load_run_manifest(run_dir)
    except RunManifestError:
        raise _config_error("The ablation run has no readable run_manifest.json.") from None
    recorded = ((manifest.get("inputs") or {}).get("cohort_extractions") or {}) if isinstance(manifest.get("inputs"), dict) else {}
    try:
        registry_path = cv_common.resolve_recorded_path(recorded.get("path"))
        registry, registry_sha = cv_common.load_registry(registry_path)
    except CliError as exc:
        raise _fail(exc.code, "split_sha_mismatch" if exc.code == EXIT_INTEGRITY else "config_invalid", str(exc)) from None
    if recorded.get("sha256") != registry_sha:
        raise _fail(EXIT_INTEGRITY, "split_sha_mismatch", "The extraction registry differs from the one the ablation run recorded.")
    extra = split_mapping.get("extra") if isinstance(split_mapping.get("extra"), dict) else {}
    if extra.get("cohort_extractions_sha256") != registry_sha:
        raise _fail(EXIT_INTEGRITY, "split_sha_mismatch", "The extraction registry is not the one the split was frozen against.")
    return registry_path, registry_sha, registry


def load_heldout_inputs(
    plan: dict[str, Any], plan_path: Path | str, *, allow_synthetic_fixture: bool = False,
    items: list[dict[str, Any]] | None = None,
) -> HeldoutInputs:
    """Load and cross-check everything a held-out stage reads (C13); never opens a test feature or touches the lock.

    Built from the same blocks as :func:`cv_common.load_cv_inputs` but pinning the TEST slides as well: ``load_labeled_dataset``,
    ``load_cv_split``, the registry the ablation run recorded, the protocol and the frozen set. Order and reasons (D-03, D-40):
    split provenance and test-set identity from the files (3), the label CSV against the split (3 ``leakage_detected``), the
    split through ``load_cv_split`` (3 ``split_sha_mismatch``), the registry and its pins (3), the frozen set (2 or 3).
    ``items`` collects one ``{name, status, detail}`` row per passed check for ``preflight.json``.
    """
    plan_path = Path(plan_path)
    provenance = check_split_provenance(plan, plan_path)
    _record(items, "split_provenance", {"split_sha256_12": _short(provenance["split_sha256"]), "sidecar": "equal",
                                        "plan_pin": "equal", "frozen_set_pin": "equal"})
    _record(items, "test_set_identity", {"test_set_sha256_12": _short(provenance["test_set_sha256"]),
                                         "n_test": provenance["n_test"], "plan_pin": "equal", "frozen_set_pin": "equal"})

    try:
        task = load_task_config(plan_ref(plan_path, plan["task_config"]))
        if task.dataset_manifest is None:
            raise _config_error("The task config must set dataset_manifest.")
        dataset = load_labeled_dataset(task.dataset_manifest, task, data_dir=None, require_files=False)
    except (TaskConfigError, LabelValidationError) as exc:
        raise _config_error(str(exc)) from None
    except OSError:
        raise _config_error("The task config or its label table cannot be read.") from None
    if task.task_id != plan["task_id"]:
        raise _config_error("The task config is not the plan's task_id.")
    real = is_real_cohort(task)
    if allow_synthetic_fixture and real:
        raise _fail(EXIT_CONFIG, "synthetic_run_refused", "--allow-synthetic-fixture is refused for a real cohort.")

    split_path = plan_ref(plan_path, plan["cv_split"])
    split_mapping = _read_json_file(split_path)
    test_ids = sorted(split_mapping["test"]["slide_ids"])
    identity = _check_labels_against_split(dataset, test_ids)
    _record(items, "test_identity", identity)
    try:
        split = load_cv_split(split_path, dataset)
    except CVSplitError as exc:
        raise _fail(EXIT_INTEGRITY, "split_sha_mismatch", f"The frozen split does not verify against the label CSV: {exc}") from None

    ablation_run_dir = resolve_run_dir(plan["ablation_run_id"], must_exist=False)
    frozen_path = ablation_run_dir / "refit" / "frozen_set.json"
    protocol_path = plan_ref(plan_path, plan["eval_protocol"])
    protocol_bytes = protocol_path.read_bytes()
    try:
        protocol = cv_common.load_frozen_protocol(protocol_path)
    except CliError as exc:
        raise _config_error(str(exc)) from None
    frozen_sha, frozen = check_frozen_set(
        plan, frozen_path, protocol, provenance["split_sha256"], provenance["test_set_sha256"]
    )
    _record(items, "frozen_set", {"sha256_12": _short(frozen_sha), "n_variants": len(frozen["variants"]),
                                  "deployed_model_id": "equal", "sidecar": "equal", "plan_pin": "equal"})

    registry_path, registry_sha, registry = _load_registry(plan, ablation_run_dir, split_mapping)
    try:
        pins = extraction_pins(registry)
    except FrozenSplitIntegrityError as exc:
        raise _fail(EXIT_INTEGRITY, "split_sha_mismatch", str(exc)) from None
    extra = split_mapping.get("extra") if isinstance(split_mapping.get("extra"), dict) else {}
    if extra.get("extraction_ids") != pins:
        raise _fail(EXIT_INTEGRITY, "split_sha_mismatch", "The extraction pins of the split and the registry differ.")
    by_id = dataset.by_slide_id()
    unpinned = [sid for sid in by_id if sid not in pins]
    if unpinned:
        raise _fail(EXIT_INTEGRITY, "split_sha_mismatch", f"{len(unpinned)} slide(s) have no extraction pin.")
    _record(items, "extraction_pins", {"n_pinned": len(pins), "n_test_pinned": sum(1 for sid in test_ids if sid in pins)})

    test_set = set(test_ids)
    return HeldoutInputs(
        plan=plan, plan_path=plan_path, plan_sha256=_sha256_bytes(plan_path.read_bytes()), task=task, dataset=dataset,
        real=real, honesty_level="SYNTHETIC-TESTED" if allow_synthetic_fixture else "TRAINED-ON-REAL",
        allow_synthetic_fixture=allow_synthetic_fixture, split_path=split_path, split_sha256=provenance["split_sha256"],
        split=split, split_mapping=split_mapping, registry_path=registry_path, registry_sha256=registry_sha,
        registry=registry, extraction_pins=dict(pins),
        dev_ids=sorted(sid for sid in by_id if sid not in test_set), test_ids=test_ids,
        test_patient_keys=sorted({dataset.patient_key(by_id[sid]) for sid in test_ids}),
        protocol_path=protocol_path, protocol_sha256=_sha256_bytes(protocol_bytes), protocol_bytes=protocol_bytes,
        protocol=protocol, ablation_run_dir=ablation_run_dir, frozen_set_path=frozen_path, frozen_set_sha256=frozen_sha,
        frozen_set=frozen, qc_csv_path=_qc_csv_path(plan),
    )


# --------------------------------------------------------------------------- the read-only lock check (D-07)
def check_lock_state(inputs: HeldoutInputs) -> dict[str, Any]:
    """The lock under ``test_set_sha256``, READ ONLY (D-07): never ``acquire``, never creates the file.

    A lock file named after the split-FILE sha is a legacy key (exit 3 ``split_sha_mismatch``, its count is never read); a
    count other than 0 means the test is already spent (exit 4 ``test_lock_count_nonzero``). Returns
    ``{task_id, test_set_sha256, lock_file_rel, access_count}``.
    """
    try:
        lock = TestLock.from_cv_split_dict(inputs.split_mapping)
    except ValueError:
        raise _fail(EXIT_INTEGRITY, "test_set_sha_mismatch", "The split's held-out block is not usable as a lock key.") from None
    legacy = lock.path.with_name(f"{inputs.split_sha256}.json")
    if legacy.exists():
        raise _fail(
            EXIT_INTEGRITY, "split_sha_mismatch",
            "A held-out lock keyed by the split-file sha exists; the lock key is test_set_sha256.",
        )
    rel = relative_to_repo(lock.path)
    try:
        count = lock.access_count()
    except (OSError, ValueError, KeyError, TypeError):
        raise _fail(
            EXIT_TEST_REFUSED, "test_lock_count_nonzero",
            "The held-out lock file is unreadable, so the test cannot be shown unspent.", lock_file_rel=rel,
        ) from None
    if count != 0:
        raise _fail(
            EXIT_TEST_REFUSED, "test_lock_count_nonzero",
            f"The held-out test set has been accessed {count} time(s); the first unlock needs 0.",
            lock_file_rel=rel, access_count=count,
        )
    return {"task_id": lock.task_id, "test_set_sha256": lock.test_set_sha256, "lock_file_rel": rel, "access_count": count}


# --------------------------------------------------------------------------- access-set members (D-05)
DEPLOYED_MEMBER_ID = "frozen:V4"
_CHUNK = 1 << 20


@dataclass
class Member:
    """One checkpoint of the access set (D-05); ``aliases`` are the registry names of the same weights.

    ``provenance`` is what the checkpoint recorded about its own training (``checkpoint`` word, ``kind`` ``refit`` or
    ``fold``, ``repeat``/``fold`` for a fold model, ``cv_split_sha256``) plus ``source_runs``, a list of
    ``(label, run directory or None)`` whose ``run_manifest.test_ids_absent`` the leakage check reads (D-03).
    """

    member_id: str
    role: str  # "frozen" | "fold" | "seed"
    variant_id: str
    model_id: str
    checkpoint_dir: Path
    weights_sha256: str
    contract_sha256: str
    temperature: float | None
    aliases: list[str] = field(default_factory=list)
    deployed: bool = False
    provenance: dict[str, Any] = field(default_factory=dict)

    def summary(self) -> dict[str, Any]:
        """The ``preflight.json`` row: ids and 12-hex prefixes only, never a path or a full hash."""
        return {
            "member_id": self.member_id, "role": self.role, "variant_id": self.variant_id, "model_id": self.model_id,
            "weights_sha256_12": _short(self.weights_sha256), "contract_sha256_12": _short(self.contract_sha256),
            "temperature": self.temperature, "aliases": sorted(self.aliases), "deployed": self.deployed,
            "checkpoint_provenance": self.provenance.get("checkpoint"), "training": self.provenance.get("kind"),
        }


def _mismatch(message: str) -> CliError:
    return _fail(EXIT_INTEGRITY, "frozen_set_mismatch", message)


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(_CHUNK), b""):
            digest.update(block)
    return digest.hexdigest()


def _confined_dir(root: Path, relative: str, what: str) -> Path:
    """``root/relative`` for a recorded relative posix path; absolute, ``..`` or escaping references exit 3."""
    pure = PurePosixPath(relative)
    if not relative or pure.is_absolute() or ".." in pure.parts:
        raise _mismatch(f"{what}: the recorded reference leaves the run directory.")
    target = (root / Path(*pure.parts)).resolve()
    if target != root.resolve() and root.resolve() not in target.parents:
        raise _mismatch(f"{what}: the recorded reference leaves the run directory.")
    return target


def _load_member_checkpoint(directory: Path, member_id: str, *, allow_synthetic: bool) -> tuple[CheckpointContract, str]:
    """``(contract, sha256 of checkpoint.json)`` of a member directory, with the full-weights check (D-05).

    A synthetic checkpoint outside fixture mode exits 4 ``synthetic_member_in_real_run`` (D-05); an unreadable contract, a
    missing weights file or weights that differ from ``weights_sha256`` exit 3 ``frozen_set_mismatch``.
    """
    try:
        contract = read_contract(directory)
        raw = (directory / CHECKPOINT_JSON).read_bytes()
    except (CheckpointError, OSError):
        raise _mismatch(f"{member_id}: no readable checkpoint contract.") from None
    if contract.is_synthetic and not allow_synthetic:
        raise _fail(
            EXIT_TEST_REFUSED, "synthetic_member_in_real_run",
            f"{member_id} is a synthetic test fixture; a real held-out run takes trained members only.",
        )
    weights = directory / contract.weights_file
    try:
        weights_ok = weights.parent == directory and _file_sha256(weights) == contract.weights_sha256
    except OSError:
        weights_ok = False
    if not _is_sha(contract.weights_sha256) or not weights_ok:
        raise _mismatch(f"{member_id}: the weights file does not match the weights_sha256 in its contract.")
    return contract, _sha256_bytes(raw)


def _temperature(contract: CheckpointContract) -> float | None:
    calibration = contract.calibration if isinstance(contract.calibration, dict) else {}
    value = calibration.get("temperature")
    return None if value is None else float(value)


def _single_checkpoint_dir(parent: Path, member_id: str) -> Path:
    """The one ``<parent>/<model id>/checkpoint.json`` directory (fold and seed layouts); anything else exits 3."""
    found = sorted(p for p in parent.glob("*") if p.is_dir() and (p / CHECKPOINT_JSON).is_file()) if parent.is_dir() else []
    if len(found) != 1:
        raise _mismatch(f"{member_id}: expected exactly one checkpoint, found {len(found)}.")
    return found[0]


def _run_label(inputs: HeldoutInputs, directory: Path) -> str:
    root = inputs.ablation_run_dir.resolve()
    resolved = directory.resolve()
    if resolved == root:
        return "ablation_run"
    return resolved.relative_to(root).as_posix() if root in resolved.parents else directory.name


def _cv_source_runs(inputs: HeldoutInputs, contract: CheckpointContract) -> list[tuple[str, Path | None]]:
    """The run named by ``training.cv.cv_run_id``: an ablation variant run (``<ablation id>__v<k>``) or a runs-dir run."""
    cv = contract.training.get("cv") if isinstance(contract.training, dict) else None
    run_id = cv.get("cv_run_id") if isinstance(cv, dict) else None
    if not isinstance(run_id, str):
        return []
    prefix = inputs.plan["ablation_run_id"] + "__"
    if run_id.startswith(prefix) and run_id[len(prefix):]:
        directory = inputs.ablation_run_dir / "variants" / run_id[len(prefix):].upper()
        return [(_run_label(inputs, directory), directory)]
    try:
        return [(run_id, resolve_run_dir(run_id, must_exist=False))]
    except RunDirError:
        return [(run_id, None)]


def _provenance_block(contract: CheckpointContract, source_runs: list[tuple[str, Path | None]]) -> dict[str, Any]:
    cv = contract.training.get("cv") if isinstance(contract.training.get("cv"), dict) else {}
    refit = contract.training.get("refit")
    is_refit = isinstance(refit, dict)
    block: dict[str, Any] = {
        "checkpoint": contract.provenance,
        "encoders": [
            {
                "encoder_id": part.get("encoder_id"), "encoder_version": part.get("encoder_version"),
                "weights_sha256": part.get("encoder_weights_sha256"),
                "preprocessing_fingerprint": part.get("preprocessing_fingerprint"),
                "embedding_dim": part.get("embedding_dim"), "license_id": part.get("license"),
            }
            for part in (contract.encoders or [])
        ],
        "kind": "refit" if is_refit else "fold",
        "cv_split_sha256": cv.get("cv_split_sha256"),
        "test_set_sha256": cv.get("test_set_sha256"),
        "repeat": cv.get("repeat"),
        "fold": cv.get("fold"),
        "source_runs": source_runs,
    }
    if is_refit:
        block["refit_train_n"], block["refit_inner_val_n"] = refit.get("train_n"), refit.get("inner_val_n")
    return block


def enumerate_members(inputs: HeldoutInputs, plan: dict[str, Any], run_dir: Path) -> list[Member]:
    """The access-set members and their registry aliases (D-05); read-only, nothing is scored.

    ``frozen:V0..V5`` come from the frozen set (``registry:`` and ``run:`` references resolved), ``fold:<V>:r<r>f<k>`` from
    exactly one checkpoint per ``variants/<V>/cv/fold_<k>_rep_<r>/checkpoint/*/`` (the plan's ``fold_models`` lists must
    equal the split's repeats and folds, RESEARCH C12) and ``seed:V4:<s>`` from ``<run_dir>/aux/seed_refits/V4_seed<s>``
    when it exists. Each frozen member's weights, contract and temperature equal its frozen-set entry. Every model in the
    registry becomes a ``registered:<model_id>`` alias of the frozen member with the same full ``weights_sha256`` (else exit
    3), and the deployed registered model must alias ``frozen:V4`` (exit 3). A synthetic member outside fixture mode exits 4.
    """
    allow = inputs.allow_synthetic_fixture
    frozen_set = inputs.frozen_set
    deployed_id = frozen_set["deployed_model_id"]
    members: list[Member] = []

    for variant in sorted(frozen_set["variants"]):
        entry = frozen_set["variants"][variant]
        member_id = f"frozen:{variant}"
        ref = entry.get("checkpoint_ref")
        scheme, _, rest = ref.partition(":") if isinstance(ref, str) else ("", "", "")
        if scheme == "registry" and MODEL_ID_PATTERN.fullmatch(rest) and rest == entry.get("model_id"):
            directory = models_dir() / rest
        elif scheme == "run":
            directory = _confined_dir(inputs.ablation_run_dir, rest, member_id)
        else:
            raise _mismatch(f"{member_id}: the frozen set's checkpoint_ref is not a registry: or run: reference.")
        contract, contract_sha = _load_member_checkpoint(directory, member_id, allow_synthetic=allow)
        if contract.model_id != entry.get("model_id"):
            raise _mismatch(f"{member_id}: the checkpoint holds another model id than the frozen set.")
        if contract.weights_sha256 != entry.get("weights_sha256"):
            raise _mismatch(f"{member_id}: the checkpoint weights differ from the frozen set's.")
        if contract_sha != entry.get("contract_sha256"):
            raise _mismatch(f"{member_id}: the checkpoint contract differs from the frozen set's contract_sha256.")
        if _temperature(contract) != entry.get("temperature"):
            raise _mismatch(f"{member_id}: the checkpoint calibration temperature differs from the frozen set's.")
        sources: list[tuple[str, Path | None]] = [("ablation_run", inputs.ablation_run_dir)]
        refit_ref = entry.get("refit_run_ref")
        if isinstance(refit_ref, str) and refit_ref.startswith("run:"):
            refit_dir = _confined_dir(inputs.ablation_run_dir, refit_ref[4:], member_id)
            sources.append((_run_label(inputs, refit_dir), refit_dir))
        sources += _cv_source_runs(inputs, contract)
        members.append(Member(
            member_id=member_id, role="frozen", variant_id=variant, model_id=contract.model_id,
            checkpoint_dir=directory, weights_sha256=contract.weights_sha256 or "", contract_sha256=contract_sha,
            temperature=_temperature(contract), deployed=member_id == DEPLOYED_MEMBER_ID,
            provenance=_provenance_block(contract, sources),
        ))
    frozen = list(members)

    fold_cfg = plan["members"].get("fold_models")
    if not isinstance(fold_cfg, dict) or not isinstance(fold_cfg.get("variants"), list):
        raise _config_error("The plan members.fold_models must name variants, repeats and folds.")
    expected_repeats = sorted({f.repeat for f in inputs.split.folds})
    expected_folds = sorted({f.fold for f in inputs.split.folds})
    if list(fold_cfg.get("repeats") or []) != expected_repeats or list(fold_cfg.get("folds") or []) != expected_folds:
        raise _mismatch("The plan's fold_models repeats and folds differ from the frozen split's.")
    for variant in fold_cfg["variants"]:
        if variant not in frozen_set["variants"]:
            raise _mismatch(f"fold_models names '{variant}', which is not a frozen variant.")
        for repeat in expected_repeats:
            for fold in expected_folds:
                member_id = f"fold:{variant}:r{repeat}f{fold}"
                unit = inputs.ablation_run_dir / "variants" / variant / "cv" / f"fold_{fold}_rep_{repeat}"
                directory = _single_checkpoint_dir(unit / "checkpoint", member_id)
                contract, contract_sha = _load_member_checkpoint(directory, member_id, allow_synthetic=allow)
                cv = contract.training.get("cv") if isinstance(contract.training.get("cv"), dict) else {}
                if (cv.get("repeat"), cv.get("fold")) != (repeat, fold):
                    raise _mismatch(f"{member_id}: the checkpoint records another fold than its directory.")
                variant_dir = inputs.ablation_run_dir / "variants" / variant
                members.append(Member(
                    member_id=member_id, role="fold", variant_id=variant, model_id=contract.model_id,
                    checkpoint_dir=directory, weights_sha256=contract.weights_sha256 or "", contract_sha256=contract_sha,
                    temperature=_temperature(contract),
                    provenance=_provenance_block(
                        contract, [("ablation_run", inputs.ablation_run_dir), (_run_label(inputs, variant_dir), variant_dir)]
                    ),
                ))

    seed_cfg = plan["members"].get("seed_refits")
    if isinstance(seed_cfg, dict) and seed_cfg.get("enabled") is True:
        variant = str(seed_cfg.get("variant"))
        for seed in seed_cfg.get("seeds") or []:
            seed_dir = Path(run_dir) / "aux" / "seed_refits" / f"{variant}_seed{seed}"
            if not (seed_dir / "checkpoint").is_dir():
                continue
            member_id = f"seed:{variant}:{seed}"
            directory = _single_checkpoint_dir(seed_dir / "checkpoint", member_id)
            contract, contract_sha = _load_member_checkpoint(directory, member_id, allow_synthetic=allow)
            members.append(Member(
                member_id=member_id, role="seed", variant_id=variant, model_id=contract.model_id,
                checkpoint_dir=directory, weights_sha256=contract.weights_sha256 or "", contract_sha256=contract_sha,
                temperature=_temperature(contract),
                provenance=_provenance_block(
                    contract, [("ablation_run", inputs.ablation_run_dir), (f"aux/seed_refits/{seed_dir.name}", seed_dir)]
                ),
            ))

    by_weights = {m.weights_sha256: m for m in frozen}
    for registered in ModelRegistry(models_dir(), allow_synthetic=allow).list_models():
        if registered.status != "available":
            continue
        try:
            contract = read_contract(models_dir() / registered.model_id)
        except (CheckpointError, OSError):
            continue
        holder = by_weights.get(contract.weights_sha256 or "")
        if holder is None:
            raise _mismatch(f"The registered model '{registered.model_id}' is not a frozen member (no frozen member has its weights).")
        holder.aliases.append(f"registered:{registered.model_id}")
    aliased = [m.member_id for m in frozen if f"registered:{deployed_id}" in m.aliases]
    if aliased != [DEPLOYED_MEMBER_ID]:
        raise _mismatch(f"The registered deployed model must alias {DEPLOYED_MEMBER_ID} (it aliases {aliased or 'no frozen member'}).")
    return members


# --------------------------------------------------------------------------- leakage from recorded provenance (D-03)
def _training_ids(member: Member, inputs: HeldoutInputs) -> tuple[list[str], int]:
    """``(training + inner-validation ids, count of the inner-validation part)`` from the member's own recorded provenance.

    A refit checkpoint (``training.refit``) and a seed refit resolve to ``split.refit``; a fold checkpoint resolves
    ``training.cv.{repeat, fold}`` against the pinned split. Anything else cannot be resolved (exit 3).
    """
    prov = member.provenance
    if prov["kind"] == "refit":
        refit = inputs.split.refit
        sizes = (prov.get("refit_train_n"), prov.get("refit_inner_val_n"))
        if sizes != (len(refit.train), len(refit.inner_val)):
            raise _fail(
                EXIT_INTEGRITY, "leakage_detected",
                f"{member.member_id}: the recorded refit sizes differ from the frozen split's refit sets.",
            )
        return [*refit.train, *refit.inner_val], len(refit.inner_val)
    repeat, fold = prov.get("repeat"), prov.get("fold")
    if not (isinstance(repeat, int) and isinstance(fold, int)) or isinstance(repeat, bool) or isinstance(fold, bool):
        raise _fail(EXIT_INTEGRITY, "leakage_detected", f"{member.member_id}: the checkpoint records no resolvable training set.")
    try:
        unit = inputs.split.fold(repeat, fold)
    except CVSplitError:
        raise _fail(
            EXIT_INTEGRITY, "leakage_detected", f"{member.member_id}: the recorded fold is not in the frozen split."
        ) from None
    return [*unit.train, *unit.inner_val], len(unit.inner_val)


def check_leakage(
    members: list[Member], inputs: HeldoutInputs, *, records: list[dict[str, Any]] | None = None
) -> list[dict[str, Any]]:
    """No member trained on a test slide (D-03); exit 3 ``leakage_detected``. Counts only in the records.

    For every member: ``training.cv.cv_split_sha256`` must be the pinned split, the training and inner-validation ids
    derived from its recorded provenance must not intersect the test ids, and every source run must carry
    ``run_manifest.test_ids_absent`` true (a missing run or flag fails). ``records`` receives one row per checked
    member as it goes, so ``preflight.json`` keeps the results up to a failure.
    """
    out = records if records is not None else []
    test_ids = set(inputs.test_ids)
    for member in members:
        prov = member.provenance
        if prov.get("cv_split_sha256") != inputs.split_sha256:
            raise _fail(
                EXIT_INTEGRITY, "leakage_detected",
                f"{member.member_id}: it was trained against another split than the pinned one.",
            )
        ids, n_inner = _training_ids(member, inputs)
        overlap = len(test_ids.intersection(ids))
        runs: list[dict[str, Any]] = []
        for label, directory in prov["source_runs"]:
            flag = None
            if directory is not None:
                try:
                    flag = _read_json_file(directory / "run_manifest.json").get("test_ids_absent")
                except (OSError, ValueError, AttributeError):
                    flag = None
            runs.append({"run": label, "test_ids_absent": flag is True})
        row = {
            "member_id": member.member_id, "training": prov["kind"], "n_training": len(ids) - n_inner,
            "n_inner_val": n_inner, "n_test_overlap": overlap, "cv_split_sha256": "equal", "source_runs": runs,
        }
        out.append(row)
        if overlap:
            raise _fail(
                EXIT_INTEGRITY, "leakage_detected",
                f"{member.member_id}: {overlap} test slide(s) are among its recorded training or inner-validation slides.",
            )
        bad = [r["run"] for r in runs if not r["test_ids_absent"]]
        if bad:
            raise _fail(
                EXIT_INTEGRITY, "leakage_detected",
                f"{member.member_id}: source run(s) {bad} do not record test_ids_absent true.",
            )
    return out


# --------------------------------------------------------------------------- test-cache coverage (D-11)
def _encoder_identities(members: list[Member]) -> list[dict[str, Any]]:
    """The encoder identities the members will read, in first-use order; two identities for one encoder id exit 3."""
    found: dict[str, dict[str, Any]] = {}
    for member in members:
        for identity in member.provenance.get("encoders", []):
            known = found.setdefault(identity["encoder_id"], identity)
            if known != identity:
                raise _mismatch(f"{member.member_id}: encoder '{identity['encoder_id']}' has another identity than an earlier member's.")
    if not found:
        raise _mismatch("No member declares an encoder; the test-cache coverage cannot be checked.")
    return list(found.values())


def check_coverage(inputs: HeldoutInputs, members: list[Member], run_dir: Path) -> dict[str, Any]:
    """The Phase 8 coverage check restricted to the TEST slides (D-11, XR-12); writes ``preflight_coverage.json``.

    ``verify_cohort_features`` runs on the registry rows of the test slides only; every row's extraction id must equal the
    split's ``extra.extraction_ids`` pin as well as the registry (C13, exit 3 ``split_sha_mismatch`` otherwise). A missing
    manifest or cache exits 6 ``missing_test_features`` and a misaligned one exits 6 ``misaligned_features`` (never 5;
    misaligned wins when both occur). The file lists slide ids, statuses and counts only. ``prepare_features.py
    --verify-only`` is never run, so Phase 8's registry evidence is not overwritten.
    """
    rows_by_id = {row.get("slide_id"): row for row in inputs.registry.get("slides", [])}
    rows = []
    for slide_id in inputs.test_ids:
        row = rows_by_id.get(slide_id)
        if row is None or row.get("extraction_id") != inputs.extraction_pins.get(slide_id):
            raise _fail(
                EXIT_INTEGRITY, "split_sha_mismatch",
                "A test slide is missing from the extraction registry or its extraction id differs from the split's pin.",
            )
        rows.append(row)
    encoders = _encoder_identities(members)
    try:
        registry = verify_cohort_features(
            processed_dir(), rows, encoders, task_id=inputs.task.task_id, dataset_sha256=inputs.dataset.sha256,
            cohort_extractions_sha256=inputs.registry_sha256, cv_split_sha256=inputs.split_sha256,
        )
    except ValueError as exc:
        raise _fail(EXIT_INTEGRITY, "split_sha_mismatch", f"The test extraction rows cannot be verified: {exc}") from None
    slides = [{"slide_id": s["slide_id"], "status": s["status"], "error_code": s["error_code"]} for s in registry["slides"]]
    n_missing = sum(s["status"] == "missing" for s in slides)
    n_misaligned = sum(s["status"] == "misaligned" for s in slides)
    summary = {
        "schema": COVERAGE_SCHEMA, "n_slides": len(slides), "n_ok": registry["summary"]["n_ok"], "n_missing": n_missing,
        "n_misaligned": n_misaligned, "encoders": [e["encoder_id"] for e in encoders],
        "extraction_pins": "equal to the split pins and the cohort_extractions registry", "slides": slides,
    }
    _write_json_atomic(Path(run_dir) / COVERAGE_FILE, summary)
    if n_misaligned:
        tail = f"; {n_missing} more slide(s) are missing" if n_missing else ""
        raise _fail(
            EXIT_MISSING_FEATURES, "misaligned_features",
            f"{n_misaligned} test slide(s) have feature caches that do not match the pinned extraction{tail}.",
        )
    if n_missing:
        raise _fail(EXIT_MISSING_FEATURES, "missing_test_features", f"{n_missing} test slide(s) lack a manifest or an encoder's feature cache.")
    return {k: summary[k] for k in ("n_slides", "n_ok", "n_missing", "n_misaligned", "encoders")}


# --------------------------------------------------------------------------- prior peeks (D-04)
def scan_prior_test_inferences(inputs: HeldoutInputs) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """Completed app inferences of a trained model on a test slide, found before the unlock (D-04); never blocks.

    Returns ``([{inference_id, model_id, created_at}], {model_id: count})``. Only those three fields of a result are
    read; no logits, probabilities or attention are looked at. The list is the manifest's ``prior_test_inferences``.
    """
    found: list[dict[str, Any]] = []
    for slide_id in inputs.test_ids:
        for result in list_inference_results(processed_dir(), slide_id):
            if result.get("model_provenance") == PROVENANCE_TRAINED:
                found.append({
                    "inference_id": result.get("inference_id"), "model_id": result.get("model_id"),
                    "created_at": result.get("created_at"),
                })
    found.sort(key=lambda r: (str(r["created_at"]), str(r["inference_id"])))
    disclosure: dict[str, int] = {}
    for record in found:
        disclosure[str(record["model_id"])] = disclosure.get(str(record["model_id"]), 0) + 1
    return found, dict(sorted(disclosure.items()))


# --------------------------------------------------------------------------- output sanitisation dry run (D-14)
def build_metadata_records(inputs: HeldoutInputs, members: list[Member]) -> list[dict[str, Any]]:
    """The metadata part of every (member, test slide) prediction record, built without scoring any model (D-14).

    ``{member_id, slide_id, patient_key, site_id, true_label}``; ``patient_key`` is the Phase 5 pseudonym (R-27), the TCGA
    barcode (``patient_id``) is read only to derive it and never enters a record.
    """
    by_id = inputs.dataset.by_slide_id()
    return [
        {
            "member_id": member.member_id, "slide_id": slide_id, "patient_key": inputs.dataset.patient_key(by_id[slide_id]),
            "site_id": by_id[slide_id].site_id, "true_label": by_id[slide_id].class_label,
        }
        for member in members
        for slide_id in inputs.test_ids
    ]


def sanitisation_dry_run(inputs: HeldoutInputs, members: list[Member]) -> dict[str, Any]:
    """Scan the metadata records with the run-file profile of ``scan_public_payload`` BEFORE the lock (D-14, R-28).

    A barcode, GDC UUID, file name or path in a record exits 3 ``sanitisation_failed``; the message carries the finding
    count and kinds only, never the text. Internal ids (``slide_...``) are allowed: these records go to git-ignored run
    files only. The same scan runs again on every file the later stages write.
    """
    records = build_metadata_records(inputs, members)
    findings = privacy.scan_public_payload(records)
    if findings:
        kinds = sorted({str(f.kind) for f in findings})
        raise _fail(
            EXIT_INTEGRITY, "sanitisation_failed",
            f"{len(findings)} identifier finding(s) in the output metadata records (kinds: {', '.join(kinds)}).",
        )
    return {"n_records": len(records), "n_members": len(members), "n_slides": len(inputs.test_ids), "n_findings": 0}


# --------------------------------------------------------------------------- device, parity gate and recipe dry check
@contextlib.contextmanager
def _inference_device(device: str, *, run_id: str, lease_timeout: float | None) -> Any:
    """``"cpu"`` (no lease, R-26) or a ``ResolvedDevice`` obtained UNDER ``gpu_session`` (lease, Ollama unload, headroom).

    A lease or headroom failure is exit 5 ``gpu_busy``; there is never a CPU fallback. ``batch_predict`` and the pipeline
    never resolve ``"auto"`` or open a GPU session themselves.
    """
    if device == "cpu":
        yield "cpu"
        return
    wait = DEFAULT_LEASE_TIMEOUT_S if lease_timeout is None else float(lease_timeout)
    try:
        with gpu_session(
            device=device, mode="on", holder_kind="cli", holder_id=run_id, purpose="heldout_preflight", wait_s=wait
        ):
            yield resolve_device(device)
    except GpuBusyError as exc:
        raise _fail(EXIT_GPU_BUSY, "gpu_busy", f"The GPU cannot be used for --device {device}: {exc}") from None


def _device_name(device: ResolvedDevice | str) -> str:
    return device if isinstance(device, str) else device.device


def _within(difference: float, tolerance: float) -> bool:
    """``difference <= tolerance`` inclusive; float noise at exactly the boundary (1e-9 relative) counts as equal."""
    return difference <= tolerance or math.isclose(difference, tolerance, rel_tol=1e-9, abs_tol=0.0)


def _tolerance(plan: dict[str, Any]) -> float:
    value = plan["inference"].get("parity_tolerance_logit")
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
        raise _config_error("The plan inference.parity_tolerance_logit must be a positive number.")
    return float(value)


def _stored_app_result(inputs: HeldoutInputs, deployed: Member) -> tuple[str, dict[str, Any]] | None:
    """The first development slide (sorted) holding a completed app result of exactly the deployed weights, or ``None``.

    The result must name the deployed model and its ``inference_id`` must be the id derived from the result's own
    ``bag_feature_key``, the model id and the deployed ``weights_sha256``; a result of other weights is not a reference.
    """
    for slide_id in inputs.dev_ids:
        for result in list_inference_results(processed_dir(), slide_id):
            key = result.get("bag_feature_key")
            if result.get("model_id") != deployed.model_id or not isinstance(key, str):
                continue
            if compute_inference_id(key, deployed.model_id, deployed.weights_sha256) == result.get("inference_id"):
                return slide_id, result
    return None


def _run_app_inference(
    inputs: HeldoutInputs, plan: dict[str, Any], deployed: Member, slide_id: str, device: ResolvedDevice | str
) -> dict[str, Any]:
    """The app path in process on ONE development slide (D-13): ``run_slide_inference`` with an explicit plan device."""
    sample = inputs.dataset.by_slide_id()[slide_id]
    request = SlideInferenceRequest(
        slide_id=slide_id,
        slide_path=raw_data_dir() / sample.slide_ref,
        extraction_dir=processed_dir() / slide_id / inputs.extraction_pins[slide_id],
        model_id=deployed.model_id,
        processed_dir=processed_dir(),
        models_dir=models_dir(),
        encoder_weights_dir=encoder_weights_dir(),
        extraction=FeatureExtractionConfig(device=_device_name(device).split(":")[0]),
        allow_synthetic_models=inputs.allow_synthetic_fixture,
        instance_chunk_size=int(plan["inference"].get("instance_chunk_size", 16384)),
    )
    try:
        return run_slide_inference(request)
    except Exception as exc:  # noqa: BLE001 - any failure of the app path blocks the unlock; the type is reported, no text
        raise _fail(
            EXIT_INTEGRITY, "parity_failed",
            f"The in-process app inference on the development parity slide failed ({type(exc).__name__}).",
        ) from None


def check_parity(
    inputs: HeldoutInputs, plan: dict[str, Any], members: list[Member], run_dir: Path, *, device: ResolvedDevice | str
) -> dict[str, Any]:
    """The app/evaluation parity gate of the deployed member (D-13); exit 3 ``parity_failed``. Test slides are never used.

    ``predict_member`` logits on one DEVELOPMENT slide are compared with the app's ``result.json`` ``class_logits``
    (a dict, converted to a vector in ``class_names`` order). The reference is the first development slide (sorted
    ``slide_id``) that already holds a completed result of the deployed weights; else the app path runs in process on the
    first development slide with ``FeatureExtractionConfig(device=<the plan's device>)``, never ``auto``.
    ``max |dlogit| <= parity_tolerance_logit`` (inclusive). ``parity.json`` is written before the verdict.
    """
    tolerance = _tolerance(plan)
    deployed = next(m for m in members if m.deployed)
    contract = read_contract(deployed.checkpoint_dir)
    found = _stored_app_result(inputs, deployed)
    if found is None:
        if not inputs.dev_ids:
            raise _config_error("The split has no development slide for the parity gate.")
        slide_id = inputs.dev_ids[0]
        result = _run_app_inference(inputs, plan, deployed, slide_id, device)
    else:
        slide_id, result = found
    if slide_id in set(inputs.test_ids):
        raise _fail(EXIT_INTEGRITY, "leakage_detected", "The parity slide is a test slide; only development slides are allowed.")
    try:
        stored = np.asarray([float(result["class_logits"][name]) for name in contract.class_names], dtype=np.float64)
    except (KeyError, TypeError, ValueError):
        raise _fail(EXIT_INTEGRITY, "parity_failed", "The app result carries no class_logits for the model's classes.") from None
    try:
        (prediction,) = predict_member(
            deployed.checkpoint_dir, [slide_id], processed_dir=processed_dir(), dataset=inputs.dataset,
            extractions=inputs.extraction_pins, device=device,
            instance_chunk_size=int(plan["inference"].get("instance_chunk_size", 16384)), return_attention=False,
            allow_synthetic=inputs.allow_synthetic_fixture,
        )
    except BagResolutionError as exc:
        raise _fail(EXIT_MISSING_FEATURES, exc.reason_code, f"The parity slide has no usable bag: {exc.message}") from None
    difference = float(np.max(np.abs(prediction.logits.astype(np.float64) - stored)))
    app_device = result.get("device")
    parity = {
        "slide_id": slide_id,
        "inference_id": result.get("inference_id"),
        "max_abs_logit_diff": difference,
        "tolerance": tolerance,
        "device_eval": _device_name(device),
        "device_app": str(app_device.get("device")) if isinstance(app_device, dict) else "unknown",
    }
    _write_json_atomic(Path(run_dir) / PARITY_FILE, parity)
    if not _within(difference, tolerance):
        raise _fail(
            EXIT_INTEGRITY, "parity_failed",
            f"The evaluation path differs from the app by {difference:.3g} in logit (tolerance {tolerance:g}).",
        )
    return parity


def recipe_dry_check(
    inputs: HeldoutInputs, plan: dict[str, Any], members: list[Member], *, slide_id: str, device: ResolvedDevice | str
) -> list[dict[str, Any]]:
    """Instantiate every pre-registered randomisation stage once, before the freeze (D-09, D-23 as amended; 10-03 gate).

    For ``frozen:<V>`` of each ``attention.variants`` and each plan level (``attention.randomisation.levels``: level name
    -> cascade stage), :func:`randomize_cascade` makes the randomised copy and :func:`attention_for_bag` runs it on the
    development parity slide's bag; no test data is read. The scheme is the Phase 10 library's own (amended 2026-10-19):
    stages are cumulative, each stage draws under ``seed + stage index`` and resets its own ``module.modules()``. A level
    naming a stage outside ``CASCADE_STAGES`` exits 2 ``config_invalid``.
    """
    attention = plan["attention"]
    randomisation = attention.get("randomisation") if isinstance(attention, dict) else None
    levels = randomisation.get("levels") if isinstance(randomisation, dict) else None
    seeds = randomisation.get("seeds") if isinstance(randomisation, dict) else None
    variants = attention.get("variants") if isinstance(attention, dict) else None
    if not isinstance(levels, dict) or not levels or not isinstance(seeds, list) or not seeds or not isinstance(variants, list):
        raise _config_error("The plan attention block needs variants, randomisation.levels and randomisation.seeds.")
    for level, stage in levels.items():
        if stage not in CASCADE_STAGES:
            raise _config_error(f"The plan level '{level}' names the unknown cascade stage '{stage}'; known: {list(CASCADE_STAGES)}.")
    if slide_id in set(inputs.test_ids):
        raise _fail(EXIT_INTEGRITY, "leakage_detected", "The recipe dry check slide is a test slide.")
    chunk = int(plan["inference"].get("instance_chunk_size", 16384))
    seed = int(seeds[0])
    by_id = {m.member_id: m for m in members}
    rows: list[dict[str, Any]] = []
    for variant in variants:
        member = by_id.get(f"frozen:{variant}")
        if member is None:
            raise _config_error(f"The plan attention variant '{variant}' is not a frozen member.")
        contract, model = load_checkpoint(member.checkpoint_dir, device=_device_name(device), allow_synthetic=inputs.allow_synthetic_fixture)
        try:
            [record] = resolve_member_bags(
                contract, [slide_id], processed_dir=processed_dir(), dataset=inputs.dataset, extractions=inputs.extraction_pins
            )
        except BagResolutionError as exc:
            raise _fail(EXIT_MISSING_FEATURES, exc.reason_code, f"The parity slide has no usable bag: {exc.message}") from None
        bag = torch.from_numpy(batch_predict._load_bag(record)).to(_device_name(device))  # the one bag loader of batch_predict
        trained = attention_for_bag(model, bag, chunk)
        for level, stage in levels.items():
            try:
                weights = attention_for_bag(randomize_cascade(model, stage, seed), bag, chunk)
            except Exception as exc:  # noqa: BLE001 - an unrunnable stage must stop the run before the freeze
                raise _config_error(f"Recipe ({variant}, {stage}) cannot be instantiated ({type(exc).__name__}).") from None
            total = float(weights.sum())
            if weights.shape != (int(bag.shape[0]),) or not np.all(np.isfinite(weights)) or abs(total - 1.0) > 1e-4:
                raise _config_error(f"Recipe ({variant}, {stage}) gave attention that is not a distribution over the bag.")
            rows.append({
                "variant_id": variant, "member_id": member.member_id, "level": level, "stage": stage, "seed": seed,
                "n_patches": int(bag.shape[0]), "status": "ok", "attention_sum": total,
                "max_abs_change": float(np.max(np.abs(weights - trained))),
            })
    return rows


# --------------------------------------------------------------------------- fixture mode and run dir
def checkout_root() -> Path:
    """The source checkout this file lives in, from ``__file__`` (never ``repo_root()``, which tests override)."""
    return Path(__file__).resolve().parents[1]


def check_fixture_dirs() -> None:
    """``--allow-synthetic-fixture`` needs a lock dir and a runs dir OUTSIDE the checkout's ``data/`` and ``experiments/runs/``."""
    root = checkout_root()
    for name, path, real in (
        ("eval locks directory", eval_locks_dir(), root / "data"),
        ("experiments runs directory", experiments_runs_dir(), root / "experiments" / "runs"),
    ):
        resolved = Path(path).resolve()
        if resolved == real or real in resolved.parents:
            raise _config_error(f"--allow-synthetic-fixture is refused: the {name} lies inside the real checkout.")


def _preflight_target(args: argparse.Namespace, plan_sha: str) -> tuple[Path, bool]:
    """``(run_dir, existed)``: ``--run-dir`` (repeat a preflight in it) or a fresh ``<stamp>_heldout_<plan-sha8>`` (not created)."""
    if args.run_dir is not None:
        run_dir = resolve_run_dir(args.run_dir, must_exist=False)
        return run_dir, run_dir.exists()
    run_dir = resolve_run_dir(make_run_id(RUN_KIND, plan_sha), must_exist=False)
    if run_dir.exists():
        raise _config_error("The run directory already exists; pass --run-dir to repeat the preflight in it.")
    return run_dir, False


def _check_reusable(run_dir: Path, plan_bytes: bytes) -> None:
    """A preflight repeated in an existing directory needs a held-out run (or an empty one) made from this very plan."""
    if not any(run_dir.iterdir()):
        return
    manifest = run_dir / "run_manifest.json"
    if manifest.exists():
        try:
            kind = load_run_manifest(run_dir).get("kind")
        except RunManifestError:
            raise _config_error("--run-dir holds an unreadable run manifest.") from None
        if kind != RUN_KIND:
            raise _config_error(f"--run-dir holds a '{kind}' run, not a held-out run.")
    elif not (run_dir / PREFLIGHT_FILE).exists():
        raise _config_error("--run-dir is not empty and is not a held-out run.")
    copy = run_dir / "config.yaml"
    if copy.exists() and copy.read_bytes() != plan_bytes:
        raise _config_error("--run-dir was created from another plan.")


# --------------------------------------------------------------------------- run files
def _write_json_atomic(path: Path, payload: Any) -> None:
    """One atomic strict-JSON write; a run-dir file holds no absolute path (D-27)."""
    assert_no_absolute_paths(payload, where=path.name)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".tmp{os.getpid()}")
    try:
        tmp.write_text(json.dumps(payload, indent=2, sort_keys=False, allow_nan=False) + "\n", encoding="utf-8")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def _write_preflight(
    run_dir: Path, *, status: str, honesty_level: str, items: list[dict[str, Any]], gates: dict[str, Any] | None,
    plan_sha: str, test_access_count: int | None, device: str, failure: dict[str, Any] | None = None,
    extras: dict[str, Any] | None = None,
) -> None:
    payload: dict[str, Any] = {
        "schema": PREFLIGHT_SCHEMA,
        "run_id": run_dir.name,
        "stage": "preflight",
        "status": status,
        "test_access_count": test_access_count,
        "rerun_count": 0,
        "subject_sha256": None,
        "honesty_level": honesty_level,
        "label": PREFLIGHT_LABEL,
        "plan_sha256": plan_sha,
        "device": device,
        "items": items,
        **(extras or {}),
        "real_data_gates": gates if gates is not None else {name: {"status": "not_checked"} for name in GATE_NAMES},
        "finished_at": _now_iso(),
    }
    if failure is not None:
        payload["failure"] = failure
    _write_json_atomic(run_dir / PREFLIGHT_FILE, payload)


def _write_stage_manifest(
    run_dir: Path, inputs: HeldoutInputs, *, stage: str, status: str, test_access: dict[str, Any] | None = None,
    deviations: list[dict[str, Any]] | None = None, extra: dict[str, Any] | None = None,
) -> Path:
    """The stage-ledger rewrite of ``run_manifest.json`` (RESEARCH C6, D-29), called at the END of every stage.

    Core keys cannot change after ``write_run_manifest``, so each stage rewrites the manifest with the mutable state
    carried forward from the prior one: ``deviations``, ``test_access`` (and its count) and the per-stage seconds.
    ``extra`` holds the stage's own non-core keys (``test_lock``, ``plan_git_check``, ``stage_seconds`` of this stage ...).
    """
    prior: dict[str, Any] | None = None
    if (run_dir / "run_manifest.json").exists():
        prior = load_run_manifest(run_dir)
    carried_deviations = list(prior.get("deviations") or []) if prior else []
    for deviation in deviations or []:
        if deviation not in carried_deviations:
            carried_deviations.append(deviation)
    if test_access is None:
        test_access = (prior or {}).get("test_access") or {
            "status": "locked", "test_access_count": 0, "test_set_sha256": inputs.split.test_set_sha256,
        }
    stage_seconds = dict((prior or {}).get("stage_seconds") or {})
    block = {key: prior[key] for key in _CARRIED_MANIFEST_KEYS if prior and key in prior}
    block.update(extra or {})
    stage_seconds.update(block.pop("stage_seconds", {}) or {})
    dataset_meta = inputs.task.extra.get("dataset") or {}
    plan = inputs.plan
    return write_run_manifest(
        run_dir,
        run_id=run_dir.name,
        kind=RUN_KIND,
        honesty_level=inputs.honesty_level,
        config_path=inputs.plan_path,
        config_sha256=inputs.plan_sha256,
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
        models=list((prior or {}).get("models") or []),
        encoders=[],
        seeds={"bootstrap": plan["metrics"]["bootstrap"]["seed"]},
        gpu_lease={"mode": "not_required"},
        test_access=test_access,
        deviations=carried_deviations,
        status=status,
        extra={
            "stage": stage,
            "stages_run": sorted({*((prior or {}).get("stages_run") or []), stage}),
            "plan_sha256": inputs.plan_sha256,
            "eval_protocol_sha256": inputs.protocol_sha256,
            "cv_split_sha256": inputs.split_sha256,
            "frozen_set_sha256": inputs.frozen_set_sha256,
            "subject_sha256": (prior or {}).get("subject_sha256"),
            "inputs": {
                "plan": {"path": relative_to_repo(inputs.plan_path), "sha256": inputs.plan_sha256},
                "cv_split": {"path": relative_to_repo(inputs.split_path), "sha256": inputs.split_sha256},
                "cohort_extractions": {"path": relative_to_repo(inputs.registry_path), "sha256": inputs.registry_sha256},
                "frozen_set": {"path": relative_to_repo(inputs.frozen_set_path), "sha256": inputs.frozen_set_sha256},
                "ablation_run_id": plan["ablation_run_id"],
            },
            "stage_seconds": stage_seconds,
            "run_started_at": (prior or {}).get("run_started_at") or _now_iso(),
            **block,
        },
    )


# --------------------------------------------------------------------------- the preflight stage
def _git_check(plan_path: Path) -> str:
    """D-10: the plan is tracked by git and clean (also in fixture mode), else exit 3 ``plan_uncommitted``."""
    if not cv_common.git_tracked_and_clean(plan_path):
        raise _fail(
            EXIT_INTEGRITY, "plan_uncommitted",
            "The held-out plan is not tracked by git or has uncommitted changes; commit it before the preflight.",
        )
    return "passed"


def run_preflight_stage(args: argparse.Namespace, session: dict[str, Any] | None = None) -> int:
    """``--stage preflight`` (part 1): plan, test identity, frozen set, read-only lock state, D-38 gates; writes the run files.

    Never calls ``TestLock.acquire`` and never creates the lock file (D-07). A failure after the run directory exists is
    recorded in ``preflight.json`` (status ``fail``, the failing item and the exit code) before it leaves through ``_fail``.
    """
    started = time.monotonic()
    session = session if session is not None else {}
    plan_path = cv_common.resolve_arg_path(args.config)
    plan_bytes = plan_path.read_bytes() if plan_path.is_file() else b""
    plan, plan_sha = load_heldout_plan(plan_path)
    if _sha256_bytes(plan_bytes) != plan_sha:
        raise _config_error("The plan changed while it was being read.")
    run_dir, existed = _preflight_target(args, plan_sha)
    if existed:
        _check_reusable(run_dir, plan_bytes)
    device = args.device or plan["inference"]["device"]
    honesty = "SYNTHETIC-TESTED" if args.allow_synthetic_fixture else "TRAINED-ON-REAL"

    experiments_runs_dir().mkdir(parents=True, exist_ok=True)
    run_dir.mkdir(exist_ok=True)
    (run_dir / "config.yaml").write_bytes(plan_bytes)
    protocol_file = plan_ref(plan_path, plan["eval_protocol"])
    if protocol_file.is_file():
        (run_dir / "eval_protocol.yaml").write_bytes(protocol_file.read_bytes())

    items: list[dict[str, Any]] = []
    extras: dict[str, Any] = {}
    try:
        git_check = _git_check(plan_path)
        _record(items, "plan_git_check", git_check)
        chain = check_plan_protocol(plan, plan_path)
        _record(items, "plan_protocol", {"protocol_sha256_12": _short(chain["protocol_sha256"]),
                                          "protocol_version": chain["protocol_version"], "agrees": True})
        inputs = load_heldout_inputs(plan, plan_path, allow_synthetic_fixture=args.allow_synthetic_fixture, items=items)
        lock = check_lock_state(inputs)
        session["count"] = lock["access_count"]
        _record(items, "test_lock", {"key": "test_set_sha256", "lock_file_rel": lock["lock_file_rel"],
                                     "access_count": lock["access_count"], "mode": "read_only"})
        gates = real_data_gates(inputs)
        for name, gate in gates.items():
            _record(items, f"gate_{name}", gate.get("detail"), status=gate["status"])
        members = enumerate_members(inputs, plan, run_dir)
        extras["members"] = [m.summary() for m in members]
        _record(items, "members", {
            "n_members": len(members), "n_frozen": sum(m.role == "frozen" for m in members),
            "n_fold": sum(m.role == "fold" for m in members), "n_seed": sum(m.role == "seed" for m in members),
            "deployed_member_id": DEPLOYED_MEMBER_ID,
        })
        leakage: list[dict[str, Any]] = []
        extras["leakage"] = leakage
        check_leakage(members, inputs, records=leakage)
        _record(items, "leakage", {"n_members_checked": len(leakage), "n_test_overlap": 0, "test_ids_absent": "all source runs"})
        coverage = check_coverage(inputs, members, run_dir)
        _record(items, "coverage", coverage)
        gates["phase8_test_caches"] = {
            "status": "pass", "detail": {"n_ok": coverage["n_ok"], "n_slides": coverage["n_slides"], "encoders": coverage["encoders"]},
        }
        _record(items, "gate_phase8_test_caches", gates["phase8_test_caches"]["detail"])
        prior, disclosure = scan_prior_test_inferences(inputs)
        extras["disclosure"] = disclosure
        _record(items, "prior_test_inferences", {"n_inferences": len(prior), "per_model": disclosure})
        _record(items, "sanitisation_dry_run", sanitisation_dry_run(inputs, members))
        with _inference_device(device, run_id=run_dir.name, lease_timeout=args.lease_timeout) as resolved:
            parity = check_parity(inputs, plan, members, run_dir, device=resolved)
            _record(items, "parity", {
                "slide_id_is_development": True, "max_abs_logit_diff": parity["max_abs_logit_diff"],
                "tolerance": parity["tolerance"], "device_eval": parity["device_eval"], "device_app": parity["device_app"],
            })
            recipes = recipe_dry_check(inputs, plan, members, slide_id=parity["slide_id"], device=resolved)
        extras["recipe_dry_check"] = recipes
        _record(items, "recipe_dry_check", {"n_recipes": len(recipes), "scheme": RECIPE_SCHEME})
    except CliError as exc:
        _record_failure(run_dir, exc, items, honesty, plan_sha, device, session.get("count"), extras)
        raise
    _write_preflight(
        run_dir, status="pass", honesty_level=inputs.honesty_level, items=items, gates=gates, plan_sha=plan_sha,
        test_access_count=lock["access_count"], device=device, extras=extras,
    )
    seconds = round(time.monotonic() - started, 3)
    _write_stage_manifest(
        run_dir, inputs, stage="preflight", status="completed",
        test_access={"status": "locked", "test_access_count": lock["access_count"], "test_set_sha256": lock["test_set_sha256"]},
        extra={
            "plan_git_check": git_check,
            "test_lock": {k: lock[k] for k in ("task_id", "test_set_sha256", "lock_file_rel")},
            "device": device,
            "prior_test_inferences": prior,
            "stage_seconds": {"preflight": seconds},
        },
    )
    print(json.dumps({
        "run_id": run_dir.name,
        "run_dir": relative_to_repo(run_dir),
        "stage": "preflight",
        "status": "pass",
        "honesty_level": inputs.honesty_level,
        "plan_sha256": plan_sha,
        "test_set_sha256": lock["test_set_sha256"],
        "test_access_count": lock["access_count"],
        "preflight": PREFLIGHT_FILE,
        "real_data_gates": {name: gate["status"] for name, gate in gates.items()},
        "resolved_paths": resolved_paths_summary(
            run_dir=run_dir, plan=plan_path, cv_split=inputs.split_path, frozen_set=inputs.frozen_set_path,
            eval_locks=eval_locks_dir(), experiments_runs=experiments_runs_dir(),
        ),
    }, indent=2))
    return EXIT_OK


def _record_failure(
    run_dir: Path, exc: CliError, items: list[dict[str, Any]], honesty: str, plan_sha: str, device: str, count: int | None,
    extras: dict[str, Any] | None = None,
) -> None:
    """Write the failing item and ``status: fail`` into ``preflight.json`` and, when a manifest exists, its last failure."""
    payload = exc.stderr_payload()
    failure = {"reason": payload.get("reason"), "exit_code": exc.code, "message": str(exc)}
    items.append({"name": f"failed:{payload.get('reason')}", "status": "fail", "detail": str(exc)})
    _write_preflight(
        run_dir, status="fail", honesty_level=honesty, items=items, gates=None, plan_sha=plan_sha,
        test_access_count=count, device=device, failure=failure, extras=extras,
    )
    if (run_dir / "run_manifest.json").exists():
        update_run_manifest(run_dir, last_failure={"reason": failure["reason"], "exit_code": exc.code, "stage": "preflight"})


# --------------------------------------------------------------------------- stages after the preflight: shared prelude
@dataclass
class _StageRun:
    """What ``seed-refits`` and ``freeze`` share: the verified plan and inputs of a run that has a passing preflight."""

    plan: dict[str, Any]
    plan_path: Path
    plan_sha256: str
    run_dir: Path
    inputs: HeldoutInputs
    lock: dict[str, Any]
    git_check: str
    preflight: dict[str, Any]
    manifest: dict[str, Any]


def _read_passing_preflight(run_dir: Path, plan_sha: str) -> dict[str, Any]:
    """``preflight.json`` of ``run_dir``, which must be a passing preflight of this very plan (else exit 2 ``config_invalid``)."""
    try:
        document = _read_json_file(run_dir / PREFLIGHT_FILE)
    except (OSError, ValueError):
        raise _config_error("The run directory has no readable preflight.json; run --stage preflight first.") from None
    if not isinstance(document, dict) or document.get("schema") != PREFLIGHT_SCHEMA or document.get("stage") != "preflight":
        raise _config_error("preflight.json is not a held-out preflight record; run --stage preflight first.")
    if document.get("status") != "pass":
        raise _config_error("The preflight of this run did not pass; fix it and repeat --stage preflight first.")
    if document.get("plan_sha256") != plan_sha:
        raise _config_error("The preflight of this run was made from another plan.")
    return document


def _check_honesty(stage: _StageRun) -> None:
    """The stage's mode (``--allow-synthetic-fixture`` or not) must be the one of the run's preflight (exit 2)."""
    if stage.preflight.get("honesty_level") != stage.inputs.honesty_level:
        raise _config_error(
            f"This stage runs as {stage.inputs.honesty_level} but the preflight of the run was {stage.preflight.get('honesty_level')}."
        )


def _open_stage(args: argparse.Namespace, stage: str, session: dict[str, Any]) -> _StageRun:
    """The prelude of ``seed-refits`` and ``freeze``: a passing preflight in ``--run-dir``, then the checks that are cheap.

    ``--run-dir`` is required and must be an existing held-out run made from this plan. The plan git check, the plan/protocol
    agreement, the held-out inputs (split, test set, frozen set) and the read-only lock state are re-run; the lock count
    must still be 0 (exit 4 otherwise) and nothing here acquires or creates the lock.
    """
    plan_path = cv_common.resolve_arg_path(args.config)
    plan_bytes = plan_path.read_bytes() if plan_path.is_file() else b""
    plan, plan_sha = load_heldout_plan(plan_path)
    if _sha256_bytes(plan_bytes) != plan_sha:
        raise _config_error("The plan changed while it was being read.")
    if args.run_dir is None:
        raise _config_error(f"--stage {stage} needs --run-dir, the run directory made by --stage preflight.")
    run_dir = resolve_run_dir(args.run_dir, must_exist=False)
    if not run_dir.is_dir():
        raise _config_error("--run-dir does not exist; run --stage preflight first.")
    _check_reusable(run_dir, plan_bytes)
    preflight_doc = _read_passing_preflight(run_dir, plan_sha)
    git_check = _git_check(plan_path)
    check_plan_protocol(plan, plan_path)
    inputs = load_heldout_inputs(plan, plan_path, allow_synthetic_fixture=args.allow_synthetic_fixture)
    lock = check_lock_state(inputs)
    session["count"] = lock["access_count"]
    manifest = load_run_manifest(run_dir)
    return _StageRun(plan, plan_path, plan_sha, run_dir, inputs, lock, git_check, preflight_doc, manifest)


def _record_stage_failure(run_dir: Path, exc: CliError, stage: str) -> None:
    """Remember the last failure of ``stage`` in the run manifest (best effort; a successful stage rewrite clears it)."""
    if (run_dir / "run_manifest.json").exists():
        with contextlib.suppress(RunManifestError):
            update_run_manifest(
                run_dir,
                last_failure={"reason": exc.stderr_payload().get("reason"), "exit_code": exc.code, "stage": stage},
            )


@dataclass(frozen=True)
class SeedRefitPlan:
    """``plan.members.seed_refits`` (D-08), validated."""

    enabled: bool
    variant: str
    seeds: tuple[int, ...]
    max_hours: float


def seed_refit_plan(plan: dict[str, Any]) -> SeedRefitPlan:
    """The seed-refit block of the plan; anything unusable exits 2 ``config_invalid``.

    ``enabled`` is a boolean (``false`` is the user's skip decision, 16-26). When enabled, ``variant`` must be a frozen
    variant other than V0 (V0 is never refit, R-29), ``seeds`` a non-empty list of distinct integers and ``max_hours``
    a positive number.
    """
    block = plan["members"].get("seed_refits")
    if not isinstance(block, dict) or not isinstance(block.get("enabled"), bool):
        raise _config_error("The plan members.seed_refits needs a boolean 'enabled'.")
    variant = block.get("variant")
    seeds = block.get("seeds")
    hours = block.get("max_hours")
    if not block["enabled"]:
        return SeedRefitPlan(False, str(variant), (), 0.0)
    if not isinstance(variant, str) or variant == "V0" or variant not in plan["members"]["frozen_variants"]:
        raise _config_error("The plan members.seed_refits.variant must be a frozen variant other than V0.")
    if (
        not isinstance(seeds, list) or not seeds or len(set(seeds)) != len(seeds)
        or not all(isinstance(s, int) and not isinstance(s, bool) for s in seeds)
    ):
        raise _config_error("The plan members.seed_refits.seeds must be a non-empty list of distinct integers.")
    if isinstance(hours, bool) or not isinstance(hours, (int, float)) or not math.isfinite(hours) or hours <= 0:
        raise _config_error("The plan members.seed_refits.max_hours must be a positive number.")
    return SeedRefitPlan(True, variant, tuple(int(s) for s in seeds), float(hours))


def _seed_skip_deviation(reason: str, **detail: Any) -> dict[str, Any]:
    """The ``deviations[]`` entry of a seed-refit skip (D-08): the budget rule or the plan's own ``enabled: false``."""
    return {"kind": "seed_refits_skipped", "decision": "D-08", "reason": reason, "message": SEED_SKIP_MESSAGE, **detail}


# --------------------------------------------------------------------------- seed-refits: auxiliary V4 refits (D-08)
def seed_refit_budget(cfg: SeedRefitPlan, refit_seconds: float) -> dict[str, Any]:
    """The D-08 budget rule: one refit per seed at the Phase 9 refit time against ``max_hours``; ``exceeded`` is strict.

    ``projected_seconds`` is ``len(seeds) x refit_seconds`` (2 x for the real plan); a projection exactly at the limit is
    inside the budget. At the measured about 6 minutes per V4 refit (RESEARCH C18) the 3 h limit never triggers.
    """
    projected = float(refit_seconds) * len(cfg.seeds)
    limit = round(cfg.max_hours * 3600.0, 6)
    return {
        "refit_seconds": float(refit_seconds), "projected_seconds": round(projected, 6), "limit_seconds": limit,
        "exceeded": projected > limit,
    }


def phase9_refit_seconds(inputs: HeldoutInputs, variant: str) -> float:
    """Seconds of the Phase 9 refit of ``variant``: ``epoch_seconds`` times the epochs in its ``refit/<V>/report.json``."""
    ref = (inputs.frozen_set["variants"].get(variant) or {}).get("refit_run_ref")
    if not isinstance(ref, str) or not ref.startswith("run:"):
        raise _config_error(f"The frozen set names no refit run for {variant}; the seed-refit budget cannot be measured.")
    try:
        report = _read_json_file(_confined_dir(inputs.ablation_run_dir, ref[4:], variant) / "report.json")
        epoch_seconds, history = report["epoch_seconds"], report["history"]
    except (OSError, ValueError, KeyError, TypeError):
        raise _config_error(f"The Phase 9 refit report of {variant} cannot be read; the seed-refit budget cannot be measured.") from None
    if (
        isinstance(epoch_seconds, bool) or not isinstance(epoch_seconds, (int, float)) or not math.isfinite(epoch_seconds)
        or epoch_seconds <= 0 or not isinstance(history, list) or not history
    ):
        raise _config_error(f"The Phase 9 refit report of {variant} has no usable epoch_seconds and history.")
    return float(epoch_seconds) * len(history)


def _phase9_device(manifest: dict[str, Any]) -> str:
    """The device recorded in the ablation run manifest's ``overrides`` (``cpu`` when none), as the refit helper reads it."""
    overrides = manifest.get("overrides")
    device = overrides.get("device") if isinstance(overrides, dict) else None
    return device if isinstance(device, str) and device else "cpu"


def _ablation_config(inputs: HeldoutInputs) -> tuple[dict[str, Any], Path, dict[str, Any]]:
    """``(ablation config, its path, the ablation run manifest)``; the file must be the one the Phase 9 run recorded.

    The path comes from the ablation run manifest (``config.path``, resolved like every recorded path) and its bytes must
    equal both the recorded sha and the run directory's ``config.yaml`` copy (exit 3 ``frozen_set_mismatch`` otherwise).
    """
    manifest = load_run_manifest(inputs.ablation_run_dir)
    recorded = manifest.get("config") if isinstance(manifest.get("config"), dict) else {}
    try:
        path = cv_common.resolve_recorded_path(recorded.get("path"))
        raw = path.read_bytes()
        copy = (inputs.ablation_run_dir / "config.yaml").read_bytes()
    except CliError as exc:
        raise _config_error(str(exc)) from None
    except OSError:
        raise _config_error("The ablation config the Phase 9 run recorded cannot be read.") from None
    if _sha256_bytes(raw) != recorded.get("sha256") or raw != copy:
        raise _mismatch("The ablation config differs from the one the Phase 9 run recorded.")
    return run_ablation.load_ablation_config(path), path, manifest


@contextlib.contextmanager
def _seed_refit_session(device: str, *, run_id: str, lease_timeout: float | None) -> Any:
    """``None`` for cpu, else ONE ``gpu_session`` (lease, Ollama unload, headroom; R-26) held for every refit of the stage.

    A lease or headroom failure is exit ``GPU_BUSY_EXIT_CODE`` ``gpu_busy`` (D-40); there is never a CPU fallback.
    """
    if device == "cpu":
        yield None
        return
    wait = DEFAULT_LEASE_TIMEOUT_S if lease_timeout is None else float(lease_timeout)
    try:
        with gpu_session(
            device=device, mode="on", holder_kind="cli", holder_id=run_id, purpose="heldout_seed_refits", wait_s=wait
        ) as session:
            yield session
    except GpuBusyError as exc:
        raise _fail(GPU_BUSY_EXIT_CODE, "gpu_busy", f"The GPU cannot be used for --device {device}: {exc}") from None


def _seed_member_id(variant: str, seed: int) -> str:
    return f"seed:{variant}:{seed}"


def _seed_model_id(variant: str, seed: int) -> str:
    return f"tcga_nsclc_aux_{variant.lower()}_seed{seed}"


def _seed_refit_done(directory: Path) -> bool:
    """A seed-refit run directory that completed (manifest ``completed``) and is therefore never trained again."""
    if not (directory / "run_manifest.json").is_file():
        return False
    try:
        return load_run_manifest(directory).get("status") == "completed"
    except RunManifestError:
        return False


def _seed_refit_record(stage: _StageRun, cfg: SeedRefitPlan, seed: int, directory: Path) -> dict[str, Any]:
    """Verify one finished seed refit and write its ``seed_refit.json`` (once); returns the record.

    Asserted: the checkpoint exists and records ``training.refit.seed``, its calibration temperature equals the frozen
    variant's (exit 3 ``frozen_set_mismatch``) and its run manifest holds ``test_ids_absent`` true (exit 3
    ``leakage_detected``). The record repeats the D-08 note that the calibration is copied from the Phase 9 refit.
    """
    member_id = _seed_member_id(cfg.variant, seed)
    checkpoint = directory / "checkpoint" / _seed_model_id(cfg.variant, seed)
    try:
        contract = read_contract(checkpoint)
        contract_sha = _sha256_bytes((checkpoint / CHECKPOINT_JSON).read_bytes())
    except (CheckpointError, OSError):
        raise _mismatch(f"{member_id}: the seed refit has no readable checkpoint.") from None
    refit = contract.training.get("refit") if isinstance(contract.training, dict) else None
    if not isinstance(refit, dict) or refit.get("seed") != seed:
        raise _mismatch(f"{member_id}: the checkpoint does not record training.refit.seed {seed}.")
    frozen_temperature = (stage.inputs.frozen_set["variants"].get(cfg.variant) or {}).get("temperature")
    if _temperature(contract) != frozen_temperature:
        raise _mismatch(f"{member_id}: the calibration temperature differs from frozen:{cfg.variant}'s.")
    try:
        absent = _read_json_file(directory / "run_manifest.json").get("test_ids_absent")
    except (OSError, ValueError, AttributeError):
        absent = None
    if absent is not True:
        raise _fail(EXIT_INTEGRITY, "leakage_detected", f"{member_id}: its run does not record test_ids_absent true.")
    target = directory / SEED_REFIT_FILE
    record = {
        "schema": SEED_REFIT_SCHEMA, "member_id": member_id, "variant_id": cfg.variant, "seed": seed,
        "model_id": contract.model_id, "weights_sha256": contract.weights_sha256, "contract_sha256": contract_sha,
        "temperature": _temperature(contract), "calibration_note": f"copied from {cfg.variant} refit; auxiliary",
        "training_ids": "split.refit", "test_ids_absent": True, "registered": False, "created_at": _now_iso(),
    }
    if target.is_file():
        with contextlib.suppress(OSError, ValueError):
            earlier = _read_json_file(target)
            if isinstance(earlier, dict) and earlier.get("weights_sha256") == record["weights_sha256"]:
                return earlier
    _write_json_atomic(target, record)
    return record


def run_seed_refits_stage(args: argparse.Namespace, session: dict[str, Any] | None = None) -> int:
    """``--stage seed-refits``: the two auxiliary V4 refits on the development data only (D-08, D-09).

    Needs a passing preflight in ``--run-dir``. The refits go through ``run_ablation.refit_variant_with_seed`` (the one refit
    implementation: ``split.refit`` only, the CV run's calibration, the pre-registered epoch count) into
    ``aux/seed_refits/<V>_seed<s>/`` under the id ``tcga_nsclc_aux_<v>_seed<s>``; they are never registered. The device is the
    one of the Phase 9 run manifest unless ``--device`` is given; with cuda ONE ``gpu_session`` is held for both refits and a
    lease or headroom failure exits ``gpu_busy`` (no CPU fallback, D-40). Budget rule: when the projection exceeds
    ``seed_refits.max_hours``, or the plan sets ``enabled: false``, no refit runs, ``deviations[]`` gains the D-08 message and
    ``evv02_partial`` is true. A completed refit is reused on a repeat; a directory without a completed run exits 2
    ``outputs_exist_without_rerun``. Each record asserts the temperature of ``frozen:<V>`` and ``test_ids_absent``.
    """
    started = time.monotonic()
    session = session if session is not None else {}
    stage = _open_stage(args, "seed-refits", session)
    try:
        return _seed_refits(args, stage, started)
    except CliError as exc:
        _record_stage_failure(stage.run_dir, exc, "seed-refits")
        raise


def _seed_refits(args: argparse.Namespace, stage: _StageRun, started: float) -> int:
    inputs, plan, run_dir = stage.inputs, stage.plan, stage.run_dir
    cfg = seed_refit_plan(plan)
    _check_honesty(stage)
    device = args.device or _phase9_device(load_run_manifest(inputs.ablation_run_dir))
    if device not in DEVICES:
        raise _config_error(f"The Phase 9 run manifest records the device '{device}'; pass --device cpu or cuda.")
    skipped: tuple[str, dict[str, Any]] | None = None
    detail: dict[str, Any] = {}
    if not cfg.enabled:
        skipped = ("disabled_by_plan", {})
    else:
        detail = seed_refit_budget(cfg, phase9_refit_seconds(inputs, cfg.variant))
        if detail["exceeded"]:
            skipped = ("budget", {**detail, "max_hours": cfg.max_hours})
    members: list[dict[str, Any]] = []
    status = "skipped" if skipped else "pass"
    if skipped is None:
        root = run_dir / SEED_REFIT_ROOT
        todo = [s for s in cfg.seeds if not _seed_refit_done(root / f"{cfg.variant}_seed{s}")]
        for seed in todo:
            if (root / f"{cfg.variant}_seed{seed}").exists():
                raise _fail(
                    EXIT_CONFIG, "outputs_exist_without_rerun",
                    f"aux/seed_refits/{cfg.variant}_seed{seed} exists without a completed refit; remove it deliberately to retrain.",
                )
        if todo:
            abl_cfg, cfg_path, _manifest = _ablation_config(inputs)
            wait = DEFAULT_LEASE_TIMEOUT_S if args.lease_timeout is None else float(args.lease_timeout)
            lease_cfg = ("auto", wait, None, cv_common.DEFAULT_MIN_FREE_VRAM_GIB)
            with _seed_refit_session(device, run_id=run_dir.name, lease_timeout=args.lease_timeout) as gpu:
                for seed in todo:
                    try:
                        run_ablation.refit_variant_with_seed(
                            abl_cfg, cfg_path, inputs.ablation_run_dir, variant=cfg.variant, seed=seed,
                            model_id=_seed_model_id(cfg.variant, seed), run_dir=root / f"{cfg.variant}_seed{seed}",
                            run_id=f"{run_dir.name}__seed_refit_{cfg.variant}_{seed}", lease_cfg=lease_cfg,
                            held_lease=None if gpu is None else gpu.lease, session_held=gpu is not None, device=device,
                        )
                    except (ValueError, TypeError) as exc:
                        raise _config_error(str(exc)) from None
        for seed in cfg.seeds:
            directory = root / f"{cfg.variant}_seed{seed}"
            record = _seed_refit_record(stage, cfg, seed, directory)
            members.append({
                "member_id": record["member_id"], "seed": seed, "model_id": record["model_id"],
                "weights_sha256_12": _short(record["weights_sha256"]), "run": f"{SEED_REFIT_ROOT}/{directory.name}",
                "status": "completed" if seed in todo else "resumed",
            })
    lock_after = check_lock_state(inputs)  # read-only again: nothing here moves the lock
    reason = skipped[0] if skipped else None
    block: dict[str, Any] = {"device": device, "skipped": reason, "members": members}
    if cfg.enabled:
        block = {"variant": cfg.variant, "seeds": list(cfg.seeds), "max_hours": cfg.max_hours, **detail, **block}
    deviations = [_seed_skip_deviation(skipped[0], **skipped[1])] if skipped else []
    seconds = round(time.monotonic() - started, 3)
    _write_stage_manifest(
        run_dir, inputs, stage="seed-refits", status="completed",
        test_access={"status": "locked", "test_access_count": lock_after["access_count"], "test_set_sha256": lock_after["test_set_sha256"]},
        deviations=deviations,
        extra={"seed_refits": block, "evv02_partial": skipped is not None, "stage_seconds": {"seed-refits": seconds}},
    )
    summary: dict[str, Any] = {
        "run_id": run_dir.name, "run_dir": relative_to_repo(run_dir), "stage": "seed-refits", "status": status,
        "honesty_level": inputs.honesty_level, "device": device, "evv02_partial": skipped is not None,
        "seed_refits": members, "test_access_count": lock_after["access_count"],
    }
    if reason:
        summary["reason"] = reason
    summary["resolved_paths"] = resolved_paths_summary(
        run_dir=run_dir, plan=stage.plan_path, cv_split=inputs.split_path, frozen_set=inputs.frozen_set_path,
        eval_locks=eval_locks_dir(), experiments_runs=experiments_runs_dir(),
    )
    print(json.dumps(summary, indent=2))
    return EXIT_OK


# --------------------------------------------------------------------------- freeze: the hashed access set (D-05, D-06, D-09)
def derived_recipes(plan: dict[str, Any]) -> list[dict[str, Any]]:
    """The derived randomisation recipes of the access set (D-23 as amended 2026-10-19), in a fixed order.

    ``rand:<parent>:<stage>:<seed>`` for every ``attention.variants`` parent ``frozen:<V>``, every distinct stage among the
    values of ``attention.randomisation.levels`` and every ``attention.randomisation.seeds`` value: the real plan has
    2 variants x 2 stages x 5 seeds = 20. They describe the Phase 10 library's scheme (cumulative stages, seed + stage index,
    each stage resets its own ``module.modules()``), so no stage or seed can be added after the freeze. A stage outside
    ``CASCADE_STAGES`` or a malformed block exits 2 ``config_invalid``.
    """
    attention = plan["attention"]
    randomisation = attention.get("randomisation") if isinstance(attention, dict) else None
    levels = randomisation.get("levels") if isinstance(randomisation, dict) else None
    seeds = randomisation.get("seeds") if isinstance(randomisation, dict) else None
    variants = attention.get("variants") if isinstance(attention, dict) else None
    if not isinstance(levels, dict) or not levels or not isinstance(seeds, list) or not seeds or not isinstance(variants, list):
        raise _config_error("The plan attention block needs variants, randomisation.levels and randomisation.seeds.")
    if not all(isinstance(s, int) and not isinstance(s, bool) for s in seeds):
        raise _config_error("The plan attention.randomisation.seeds must be integers.")
    stages = list(dict.fromkeys(levels.values()))
    for stage in stages:
        if stage not in CASCADE_STAGES:
            raise _config_error(f"The plan names the unknown cascade stage '{stage}'; known: {list(CASCADE_STAGES)}.")
    recipes: list[dict[str, Any]] = []
    for variant in variants:
        parent = f"frozen:{variant}"
        for stage in stages:
            for seed in seeds:
                recipes.append({
                    "recipe_id": f"rand:{parent}:{stage}:{seed}", "parent_member_id": parent, "stage": stage, "seed": int(seed),
                })
    return recipes


def build_access_set(
    inputs: HeldoutInputs, plan: dict[str, Any], members: list[Member], plan_sha256: str, *, created_at: str | None = None
) -> dict[str, Any]:
    """The D-06 access-set document ``heldout-access-set/1.0`` (members, aliases, derived recipes); pure, nothing is written.

    The TestLock subject is this mapping WITHOUT ``created_at`` (:func:`access_subject`); every other key, including the
    schema, is part of it, so a changed member, alias or recipe is a different subject. ``deployed_member_id`` is the
    literal ``frozen:V4`` (D-05) and exactly one member is flagged deployed. A recipe whose parent is not a member exits 2.
    """
    deployed = [m.member_id for m in members if m.deployed]
    if deployed != [DEPLOYED_MEMBER_ID]:
        raise _mismatch(f"Exactly {DEPLOYED_MEMBER_ID} must be the deployed member (found {deployed or 'none'}).")
    derived = derived_recipes(plan)
    known = {m.member_id for m in members}
    for recipe in derived:
        if recipe["parent_member_id"] not in known:
            raise _config_error(f"The recipe {recipe['recipe_id']} names a parent that is not an access-set member.")
    return {
        "schema": ACCESS_SET_SCHEMA,
        "task_id": inputs.task.task_id,
        "cv_split_sha256": inputs.split_sha256,
        "test_set_sha256": inputs.split.test_set_sha256,
        "eval_protocol_sha256": inputs.protocol_sha256,
        "plan_sha256": plan_sha256,
        "ablation_run_id": plan["ablation_run_id"],
        "frozen_set_sha256": inputs.frozen_set_sha256,
        "deployed_member_id": DEPLOYED_MEMBER_ID,
        "members": [
            {
                "member_id": m.member_id, "role": m.role, "variant_id": m.variant_id, "model_id": m.model_id,
                "weights_sha256": m.weights_sha256, "contract_sha256": m.contract_sha256,
                "aliases": sorted(m.aliases), "deployed": m.deployed,
            }
            for m in members
        ],
        "derived": derived,
        "created_at": created_at or _now_iso(),
    }


def access_subject(document: dict[str, Any]) -> dict[str, Any]:
    """The TestLock subject of an access-set document: the document without ``created_at`` (D-06, D-07)."""
    return {key: value for key, value in document.items() if key != "created_at"}


def _check_seed_members(plan: dict[str, Any], members: list[Member], manifest: dict[str, Any]) -> bool:
    """Whether EVV-02 is partial; a seed refit the plan asks for but the run lacks exits 3 (D-08, D-09).

    With seed refits disabled by the plan, or recorded as skipped by the budget rule (``evv02_partial`` in the manifest),
    no seed member is required. Otherwise every plan seed must be a member, because a member added after the freeze would
    be a second access.
    """
    cfg = seed_refit_plan(plan)
    if not cfg.enabled:
        return True
    present = {m.member_id for m in members if m.role == "seed"}
    missing = [f"seed:{cfg.variant}:{seed}" for seed in cfg.seeds if f"seed:{cfg.variant}:{seed}" not in present]
    if missing and manifest.get("evv02_partial") is not True:
        raise _mismatch(
            f"{len(missing)} planned seed refit(s) are missing ({', '.join(missing)}); run --stage seed-refits before the freeze."
        )
    return bool(missing)


def run_freeze_stage(args: argparse.Namespace, session: dict[str, Any] | None = None) -> int:
    """``--stage freeze``: write ``test/test_access_set.json`` once (D-06, D-09); the lock is never touched.

    Needs a passing preflight in ``--run-dir``. Order: refuse an existing access set (exit 2 ``outputs_exist_without_rerun``),
    re-run the D-38 gates, :func:`enumerate_members` (a missing or unloadable member exits 3, a synthetic one outside
    fixture mode exits 4), the seed-member rule, :func:`check_leakage` over every member including the seed refits whose
    inputs are ``split.refit``, and a full :func:`load_checkpoint` (weights SHA verified) of every member. The document is
    scanned with the output-sanitisation profile (D-14), written atomically, and ``freeze`` and ``subject_sha256`` go into the
    run manifest. A plan with ``seed_refits.enabled: false`` records the D-08 deviation and ``evv02_partial``.
    """
    started = time.monotonic()
    session = session if session is not None else {}
    stage = _open_stage(args, "freeze", session)
    try:
        return _freeze(stage, started)
    except CliError as exc:
        _record_stage_failure(stage.run_dir, exc, "freeze")
        raise


def _freeze(stage: _StageRun, started: float) -> int:
    inputs, plan, run_dir = stage.inputs, stage.plan, stage.run_dir
    target = run_dir / ACCESS_SET_FILE
    if target.exists():
        raise _fail(
            EXIT_CONFIG, "outputs_exist_without_rerun",
            "test/test_access_set.json already exists; the access set is written once and never overwritten.",
        )
    gates = real_data_gates(inputs)
    members = enumerate_members(inputs, plan, run_dir)
    _check_honesty(stage)
    partial = _check_seed_members(plan, members, stage.manifest)
    leakage = check_leakage(members, inputs)
    for member in members:
        try:
            load_checkpoint(member.checkpoint_dir, device="cpu", allow_synthetic=inputs.allow_synthetic_fixture)
        except (CheckpointError, OSError):
            raise _mismatch(f"{member.member_id}: the checkpoint cannot be loaded with its weights SHA verified.") from None
    document = build_access_set(inputs, plan, members, stage.plan_sha256)
    findings = privacy.scan_public_payload(document)
    if findings:
        kinds = sorted({str(f.kind) for f in findings})
        raise _fail(
            EXIT_INTEGRITY, "sanitisation_failed",
            f"{len(findings)} identifier finding(s) in the access set (kinds: {', '.join(kinds)}).",
        )
    subject_sha = subject_sha256(access_subject(document))
    _write_json_atomic(target, document)
    lock_after = check_lock_state(inputs)  # read-only again: the freeze never moves the lock
    seconds = round(time.monotonic() - started, 3)
    deviations = []
    cfg = seed_refit_plan(plan)
    if not cfg.enabled:
        deviations.append(_seed_skip_deviation("disabled_by_plan"))
    n_seed = sum(m.role == "seed" for m in members)
    freeze_record = {
        "file": ACCESS_SET_FILE, "sha256": _sha256_bytes(target.read_bytes()), "subject_sha256": subject_sha,
        "n_members": len(members), "n_frozen": sum(m.role == "frozen" for m in members),
        "n_fold": sum(m.role == "fold" for m in members), "n_seed": n_seed, "n_derived": len(document["derived"]),
        "deployed_member_id": document["deployed_member_id"], "test_set_sha256": document["test_set_sha256"],
        "n_leakage_checked": len(leakage), "gates": {name: gate["status"] for name, gate in gates.items()},
    }
    _write_stage_manifest(
        run_dir, inputs, stage="freeze", status="completed",
        test_access={"status": "locked", "test_access_count": lock_after["access_count"], "test_set_sha256": lock_after["test_set_sha256"]},
        deviations=deviations,
        extra={"freeze": freeze_record, "subject_sha256": subject_sha, "evv02_partial": partial, "stage_seconds": {"freeze": seconds}},
    )
    print(json.dumps({
        "run_id": run_dir.name,
        "run_dir": relative_to_repo(run_dir),
        "stage": "freeze",
        "status": "pass",
        "honesty_level": inputs.honesty_level,
        "access_set": ACCESS_SET_FILE,
        "subject_sha256": subject_sha,
        "n_members": len(members),
        "n_seed_members": n_seed,
        "n_derived": len(document["derived"]),
        "deployed_member_id": document["deployed_member_id"],
        "evv02_partial": partial,
        "test_set_sha256": document["test_set_sha256"],
        "test_access_count": lock_after["access_count"],
        "resolved_paths": resolved_paths_summary(
            run_dir=run_dir, plan=stage.plan_path, cv_split=inputs.split_path, frozen_set=inputs.frozen_set_path,
            eval_locks=eval_locks_dir(), experiments_runs=experiments_runs_dir(),
        ),
    }, indent=2))
    return EXIT_OK


# --------------------------------------------------------------------------- CLI
def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", required=True, type=Path, help="the committed held-out plan (kind: vision_heldout)")
    ap.add_argument("--stage", required=True, choices=STAGES, help="stage to run (D-09 order)")
    ap.add_argument("--run-dir", default=None, metavar="RUN", help="a run id or a direct child of the experiments runs dir")
    ap.add_argument("--confirm-unlock", action="store_true", help="the first real unlock (later stages only)")
    ap.add_argument("--new-test-access", action="store_true", help="a different subject against a used lock (later stages only)")
    ap.add_argument("--reason", default=None, help="reason text of --new-test-access or --rerun (later stages only)")
    ap.add_argument("--rerun", action="store_true", help="recompute outputs of a spent test (later stages only)")
    ap.add_argument("--device", choices=DEVICES, default=None, help="inference device (default: the plan's inference.device)")
    ap.add_argument(
        "--lease-timeout", type=float, default=None, metavar="SECONDS",
        help=f"seconds to wait for the GPU lease with --device cuda (default {DEFAULT_LEASE_TIMEOUT_S:g})",
    )
    ap.add_argument(
        "--allow-synthetic-fixture", action="store_true",
        help="tests only: accept synthetic members, force SYNTHETIC-TESTED, refuse real data and runs directories",
    )
    return ap


def _check_stage_flags(args: argparse.Namespace) -> None:
    """A flag that the chosen stage does not take exits 2 (a ``--confirm-unlock`` can never reach a stage that ignores it)."""
    given = {
        "run_dir": args.run_dir is not None, "confirm_unlock": args.confirm_unlock,
        "new_test_access": args.new_test_access, "reason": args.reason is not None, "rerun": args.rerun,
        "device": args.device is not None, "lease_timeout": args.lease_timeout is not None,
        "allow_synthetic_fixture": args.allow_synthetic_fixture,
    }
    refused = sorted(_FLAG_OPTIONS[name] for name, used in given.items() if used and name not in STAGE_FLAGS[args.stage])
    if refused:
        raise _config_error(f"{', '.join(refused)} not accepted by --stage {args.stage}.")
    if args.lease_timeout is not None and not args.lease_timeout > 0:
        raise _config_error("--lease-timeout must be a positive number of seconds.")


def _run(args: argparse.Namespace, session: dict[str, Any]) -> int:
    _check_stage_flags(args)
    if args.allow_synthetic_fixture:
        check_fixture_dirs()
    if args.stage == "preflight":
        return run_preflight_stage(args, session)
    if args.stage == "seed-refits":
        return run_seed_refits_stage(args, session)
    if args.stage == "freeze":
        return run_freeze_stage(args, session)
    raise _config_error(f"--stage {args.stage} is not available.")  # pragma: no cover - argparse restricts the choices


def _peek_count(args: argparse.Namespace) -> int | None:
    """The lock count for the closing stdout line of a failed run, read-only; ``None`` when it cannot be determined."""
    try:
        plan_path = cv_common.resolve_arg_path(args.config)
        plan = yaml.safe_load(plan_path.read_bytes())
        document = _read_json_file(plan_ref(plan_path, plan["cv_split"]))
        return TestLock.from_cv_split_dict(document).access_count()
    except Exception:  # noqa: BLE001 - best effort: any problem means "unknown", never a second failure
        return None


def _emit_failure(payload: dict[str, Any], code: int, args: argparse.Namespace, session: dict[str, Any]) -> int:
    print(json.dumps(payload), file=sys.stderr)
    count = session.get("count")
    if count is None and payload.get("reason") not in _USAGE_REASONS:
        count = _peek_count(args)
    if count is not None:
        print(access_count_line(int(count)))
    return code


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    session: dict[str, Any] = {"count": None}
    try:
        code = _run(args, session)
    except CliError as exc:
        return _emit_failure(exc.stderr_payload(), exc.code, args, session)
    except RunDirError as exc:
        payload = {"error": "run_dir_outside_runs", "reason": "run_dir_outside_runs", "message": str(exc), "exit_code": EXIT_CONFIG}
        return _emit_failure(payload, EXIT_CONFIG, args, session)
    except PathConfigError as exc:
        payload = {"error": "config_invalid", "reason": "config_invalid", "message": str(exc), "exit_code": EXIT_CONFIG}
        return _emit_failure(payload, EXIT_CONFIG, args, session)
    except RunManifestError as exc:
        payload = {"error": "config_invalid", "reason": "config_invalid", "message": f"run manifest: {exc}", "exit_code": EXIT_CONFIG}
        return _emit_failure(payload, EXIT_CONFIG, args, session)
    print(access_count_line(int(session["count"])))
    return code


if __name__ == "__main__":
    sys.exit(main())
