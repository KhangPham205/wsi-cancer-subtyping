"""The held-out test evaluation CLI of Phase 16 (EVV-01; D-03, D-07, D-09, D-10, D-27, D-29, D-38, D-40).

One command runs the single unlock of the held-out test as separate stages (D-09)::

    preflight -> seed-refits -> freeze -> run (unlock) -> attention

This module currently holds the CLI contract, the committed-plan loader, the held-out input loader, the whole
``preflight`` stage (16-11 and 16-13), the two stages that complete the access set before the unlock (16-15):
``seed-refits`` (the two auxiliary V4 refits on the development data only, D-08) and ``freeze`` (the hashed
``test/test_access_set.json``, D-06; it never touches the lock), and the ``run`` stage (16-17), the single unlock: every
member is scored on the identical test slides through the app path under one ``TestLock.acquire`` and every EVV-01
artifact is published atomically with the access record and the manifest. All three later stages need ``--run-dir`` of a
run with a passing preflight. The later stages extend :data:`STAGES`, :data:`STAGE_FLAGS` and the ``--stage`` choices of
:func:`build_parser`.

After the unlock (16-20) the run stage has two disclosed paths and no silent one: ``--rerun --reason TEXT`` recomputes a
code-only fix into ``test/rerun_<n>/`` under the SAME access (count unchanged, ``run_manifest.reruns[]`` with the reason, the
commit and the files changed), and ``--new-test-access --reason TEXT`` evaluates a different frozen set, in a run directory
of its own, as a counted second access (every label then reads "test accessed 2 time(s)"). Nothing else can touch the test
twice: outputs that exist are never overwritten (exit 2 ``outputs_exist_without_rerun``) and the lock is keyed by the test
membership, never by the split file.

The ``attention`` stage (16-21, D-22..D-26, D-39) is the ONLY route to held-out attention: after the unlock it reuses the
evaluation grant in process (``TestLock.acquire`` with ``new_access=False`` and ``confirm_first_access=False`` under the
frozen subject, so the count stays 1) and runs the Phase 10 attention library on the members' test bags. Read only, it first
checks that the lock already holds an access of this run's subject (else exit 4 ``attention_before_unlock``; it never makes
an access) and it accepts neither ``--confirm-unlock`` nor ``--new-test-access``. ``--rerun --reason TEXT`` recomputes into
``test/rerun_<n>/`` under the same access, like the run stage. ``experiments/attention_checks.py`` is never imported or spawned.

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

A model change after the unlock is PREPARED the same way it is run (16-35, D-02, D-07): ``--stage preflight``,
``--stage seed-refits`` and ``--stage freeze`` of a new run directory take ``--new-test-access --reason TEXT`` and then
accept a spent lock (count >= 1; with the flag a count of 0 is refused, the first access is made with ``--confirm-unlock``).
They stay read-only: the lock is read through ``TestLock.access_count()`` and ``accesses()`` only, and the one ``acquire``
is the run stage's. The preflight records ``new_test_access`` (reason, lock count at preparation, prepared access index) and
every later stage of that run needs the flag with the same reason and the same lock count (a drift is exit 2, before the
lock). A frozen set that is already a recorded access is never a second access from another run directory (exit 4
``subject_already_accessed``); a code-only fix is ``--rerun`` in the run of that access.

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
3     (also) ``post_unlock_failed`` (an unexpected error after the lock recorded the access; no result was published)
4     ``test_lock_count_nonzero``, ``first_access_requires_confirmation``, ``new_test_access_requires_reason``,
      ``reason_too_short``, ``attention_before_unlock``, ``synthetic_member_in_real_run``, ``no_recorded_access``,
      ``test_lock_busy``, ``subject_already_accessed``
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
import re
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Any

import cv_common
import h5py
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
from wsi_ai.evaluation import attention_checks as attention_lib
from wsi_ai.evaluation import bias, heldout, wording
from wsi_ai.evaluation.attention_checks import CASCADE_STAGES
from wsi_ai.evaluation.calibration import apply_temperature
from wsi_ai.evaluation.cv_analysis import SCAN_IDENTIFIER_KINDS, scan_run_dir
from wsi_ai.evaluation.run_manifest import (
    RunManifestError,
    git_state,
    load_run_manifest,
    make_run_id,
    update_run_manifest,
    write_run_manifest,
)
from wsi_ai.evaluation.test_lock import (
    MIN_REASON_CHARS,
    TestAccessGrant,
    TestAccessRefused,
    TestLock,
    access_count_line,
    subject_sha256,
    write_test_access_record,
)
from wsi_ai.features.extractor import FeatureExtractionConfig
from wsi_ai.inference import batch_predict
from wsi_ai.inference.attention_probes import attention_for_bag, deletion_probe, randomize_cascade
from wsi_ai.inference.batch_predict import (
    BagResolutionError,
    MemberPrediction,
    predict_member,
    resolve_member_bags,
    torch_threads,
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
from wsi_ai.models.model_card import load_model_card
from wsi_ai.models.model_registry import ModelRegistry
from wsi_ai.runtime.device import ResolvedDevice, resolve_device
from wsi_ai.runtime.filelock import LockBusyError
from wsi_ai.runtime.gpu_lease import GpuBusyError
from wsi_ai.runtime.gpu_session import GPU_BUSY_EXIT_CODE, gpu_session
from wsi_ai.runtime.paths import (
    PathConfigError,
    PathLeakError,
    RunDirError,
    assert_no_absolute_paths,
    encoder_weights_dir,
    eval_locks_dir,
    experiments_runs_dir,
    models_dir,
    processed_dir,
    raw_data_dir,
    relative_to_repo,
    repo_root,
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
#: D-09 order: preflight, seed-refits, freeze, run (the unlock), attention (16-21; it reuses the run's grant, D-39).
STAGES = ("preflight", "seed-refits", "freeze", "run", "attention")
PREFLIGHT_SCHEMA = "heldout-preflight/1.0"
PREFLIGHT_FILE = "preflight.json"
PREFLIGHT_LABEL = "preflight check; no held-out result exists yet"
#: The label of a preflight that prepares a new test access (16-35); ``{count}`` is the lock count at preparation.
PREFLIGHT_NEW_ACCESS_LABEL = (
    "preflight check for a new test access; the held-out test has been accessed {count} time(s); "
    "no held-out result of this run exists yet"
)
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
    "run", "lock_file_sha256_after", "torch_threads", "reruns", "attention", "new_test_access",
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
    # 16-35: the three preparation stages take --new-test-access --reason to prepare a model change after the first access
    "preflight": frozenset({"run_dir", "new_test_access", "reason", "device", "lease_timeout", "allow_synthetic_fixture"}),
    "seed-refits": frozenset({"run_dir", "new_test_access", "reason", "device", "lease_timeout", "allow_synthetic_fixture"}),
    "freeze": frozenset({"run_dir", "new_test_access", "reason", "allow_synthetic_fixture"}),
    "run": frozenset({
        "run_dir", "confirm_unlock", "rerun", "new_test_access", "reason", "device", "lease_timeout", "allow_synthetic_fixture",
    }),
    # no --confirm-unlock and no --new-test-access: the attention stage can neither make the first access nor a second one
    "attention": frozenset({"run_dir", "rerun", "reason", "device", "lease_timeout", "allow_synthetic_fixture"}),
}
_FLAG_OPTIONS = {
    "run_dir": "--run-dir", "confirm_unlock": "--confirm-unlock", "new_test_access": "--new-test-access",
    "reason": "--reason", "rerun": "--rerun", "device": "--device", "lease_timeout": "--lease-timeout",
    "allow_synthetic_fixture": "--allow-synthetic-fixture",
}


def _stages_taking(name: str) -> str:
    """``"stages: a, b"`` for the stages whose :data:`STAGE_FLAGS` entry holds ``name`` (the --help text cannot drift)."""
    return "stages: " + ", ".join(stage for stage in STAGES if name in STAGE_FLAGS[stage])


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
    from the Phase 9 comparison file; T-D1 / T-D2 = ``protocol.hypotheses.descriptive`` (in order);
    ``plan.shortcut_review_trigger.test_roc_auc_gt`` = ``heldout.SHORTCUT_ROC_AUC_THRESHOLD`` (the one threshold the code applies).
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
    trigger = plan.get("shortcut_review_trigger")
    trigger_value = trigger.get("test_roc_auc_gt") if isinstance(trigger, dict) else None
    if isinstance(trigger_value, bool) or trigger_value != heldout.SHORTCUT_ROC_AUC_THRESHOLD:
        # WR-06: the threshold in effect is the code's; the pre-registered plan must say the same number, never another one
        problems.append("shortcut_review_trigger.test_roc_auc_gt")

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
    # IN-02 (D-16): calibration_on_test and selective_prediction score the LAST class; a plan that names another positive
    # class for the AUC would leave the artifacts of one run on two classes. Every stage reads the plan through this loader.
    positive = plan["metrics"].get("positive_class_for_auc") if isinstance(plan.get("metrics"), dict) else None
    if positive is not None and positive != task.class_names[-1]:
        raise _config_error(
            f"metrics.positive_class_for_auc must be {task.class_names[-1]!r}, the last class of the task "
            "(calibration and selective prediction score it)."
        )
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
def check_lock_state(inputs: HeldoutInputs, *, allow_spent: bool = False) -> dict[str, Any]:
    """The lock under ``test_set_sha256``, READ ONLY (D-07): never ``acquire``, never creates the file.

    A lock file named after the split-FILE sha is a legacy key (exit 3 ``split_sha_mismatch``, its count is never read); a
    count other than 0 means the test is already spent (exit 4 ``test_lock_count_nonzero``) unless ``allow_spent`` is set,
    which the ``run`` stage does (a restart after the unlock, and the refusal of a different subject, are decided by
    ``TestLock.acquire`` itself) and the three preparation stages do with ``--new-test-access --reason`` (16-35).
    Returns ``{task_id, test_set_sha256, lock_file_rel, access_count}``.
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
    if count != 0 and not allow_spent:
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
        if contract.task.get("task_id") != inputs.task.task_id:
            continue  # WR-04: a model of another task is never a candidate member; it must not block the spent access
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
def _inference_device(
    device: str, *, run_id: str, lease_timeout: float | None, purpose: str = "heldout_preflight"
) -> Any:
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
            device=device, mode="on", holder_kind="cli", holder_id=run_id, purpose=purpose, wait_s=wait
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


def _refuse_spent_run_dir(run_dir: Path) -> None:
    """A preflight is never repeated in a run directory that holds a frozen access set or unlock outputs (CR-01, exit 2).

    Repeating it there would run against a spent lock, fail with ``test_lock_count_nonzero`` and leave a failing record where
    the passing one of the run was; the attention stage and the code-only rerun need that passing record.
    """
    for relpath in (ACCESS_SET_FILE, f"{TEST_DIR}/{METRICS_FILE}", f"{TEST_DIR}/test_access.json"):
        if (run_dir / relpath).exists():
            raise _config_error(
                "--run-dir already holds a frozen access set or unlock outputs; a preflight is not repeated in it."
            )


def _check_prepare_modes(args: argparse.Namespace) -> None:
    """``--new-test-access`` and ``--reason`` of the preparation stages come as a pair (exit 2 ``config_invalid``; nothing is read)."""
    if args.reason is not None and not args.new_test_access:
        raise _config_error("--reason belongs to --new-test-access at this stage.")
    if args.new_test_access and args.reason is None:
        raise _config_error("--new-test-access needs --reason TEXT (at least 10 non-space characters).")


def _scan_reason(text: str) -> None:
    """The reason enters recorded evidence, so the privacy scanner sees it first (exit 3 ``sanitisation_failed``).

    The message names the finding kinds only, never the text (T-16-124).
    """
    findings = privacy.scan_public_payload({"reason": text})
    if findings:
        kinds = sorted({str(f.kind) for f in findings})
        raise _fail(
            EXIT_INTEGRITY, "sanitisation_failed",
            f"{len(findings)} identifier finding(s) in the reason (kinds: {', '.join(kinds)}); reword it.",
        )


def _check_new_access_reason(text: str | None) -> str:
    """The reason of a prepared new access: the ``TestLock`` length rule (exit 4 ``reason_too_short``), then the privacy scan."""
    reason = _check_reason(text)
    _scan_reason(reason)
    return reason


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
    extras: dict[str, Any] | None = None, file_name: str = PREFLIGHT_FILE, label: str = PREFLIGHT_LABEL,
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
        "label": label,
        "plan_sha256": plan_sha,
        "device": device,
        "items": items,
        **(extras or {}),
        "real_data_gates": gates if gates is not None else {name: {"status": "not_checked"} for name in GATE_NAMES},
        "finished_at": _now_iso(),
    }
    if failure is not None:
        payload["failure"] = failure
    _write_json_atomic(run_dir / file_name, payload)


def _write_stage_manifest(
    run_dir: Path, inputs: HeldoutInputs, *, stage: str, status: str, test_access: dict[str, Any] | None = None,
    deviations: list[dict[str, Any]] | None = None, extra: dict[str, Any] | None = None,
    models: list[dict[str, Any]] | None = None, gpu_lease: dict[str, Any] | None = None,
) -> Path:
    """The stage-ledger rewrite of ``run_manifest.json`` (RESEARCH C6, D-29), called at the END of every stage.

    Core keys cannot change after ``write_run_manifest``, so each stage rewrites the manifest with the mutable state
    carried forward from the prior one: ``deviations``, ``test_access`` (and its count) and the per-stage seconds.
    ``extra`` holds the stage's own non-core keys (``test_lock``, ``plan_git_check``, ``stage_seconds`` of this stage ...).
    ``models`` (the run stage's member weight shas, D-29) and ``gpu_lease`` replace the carried or default value when given.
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
        models=list(models) if models is not None else list((prior or {}).get("models") or []),
        encoders=[],
        seeds={"bootstrap": plan["metrics"]["bootstrap"]["seed"]},
        gpu_lease=gpu_lease if gpu_lease is not None else {"mode": "not_required"},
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
    _check_prepare_modes(args)
    new_reason = _check_new_access_reason(args.reason) if args.new_test_access else None
    run_dir, existed = _preflight_target(args, plan_sha)
    if existed:
        _check_reusable(run_dir, plan_bytes)
        _refuse_spent_run_dir(run_dir)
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
        lock = check_lock_state(inputs, allow_spent=args.new_test_access)
        session["count"] = lock["access_count"]
        if new_reason is not None:
            if lock["access_count"] == 0:
                raise _config_error(
                    "--new-test-access needs a recorded first access to be new against; the first access is made "
                    "with --confirm-unlock."
                )
            prepared = {
                "reason": new_reason, "lock_access_count_at_preparation": lock["access_count"],
                "prepared_access_index": lock["access_count"] + 1, "prepared_at": _now_iso(),
            }
            extras["new_test_access"] = prepared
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
        label=PREFLIGHT_LABEL if new_reason is None else PREFLIGHT_NEW_ACCESS_LABEL.format(count=lock["access_count"]),
    )
    seconds = round(time.monotonic() - started, 3)
    manifest_extra: dict[str, Any] = {
        "plan_git_check": git_check,
        "test_lock": {k: lock[k] for k in ("task_id", "test_set_sha256", "lock_file_rel")},
        "device": device,
        "prior_test_inferences": prior,
        "stage_seconds": {"preflight": seconds},
    }
    if new_reason is not None:
        manifest_extra["new_test_access"] = extras["new_test_access"]
    _write_stage_manifest(
        run_dir, inputs, stage="preflight", status="completed",
        test_access={"status": "locked", "test_access_count": lock["access_count"], "test_set_sha256": lock["test_set_sha256"]},
        extra=manifest_extra,
    )
    summary: dict[str, Any] = {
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
    }
    if new_reason is not None:
        summary["new_test_access"] = extras["new_test_access"]
    print(json.dumps(summary, indent=2))
    return EXIT_OK


def _record_failure(
    run_dir: Path, exc: CliError, items: list[dict[str, Any]], honesty: str, plan_sha: str, device: str, count: int | None,
    extras: dict[str, Any] | None = None,
) -> None:
    """Write the failing item and ``status: fail`` into ``preflight.json`` and, when a manifest exists, its last failure.

    An existing passing ``preflight.json`` is never replaced by a failure (CR-01): the failing record is written beside it as
    ``preflight.failed.<time>.json`` and the pass record stays the one the later stages read.
    """
    payload = exc.stderr_payload()
    failure = {"reason": payload.get("reason"), "exit_code": exc.code, "message": str(exc)}
    items.append({"name": f"failed:{payload.get('reason')}", "status": "fail", "detail": str(exc)})
    file_name = PREFLIGHT_FILE
    with contextlib.suppress(OSError, ValueError):
        existing = _read_json_file(run_dir / PREFLIGHT_FILE)
        if isinstance(existing, dict) and existing.get("status") == "pass":
            file_name = f"preflight.failed.{_now_iso().replace(':', '')}.json"
    _write_preflight(
        run_dir, status="fail", honesty_level=honesty, items=items, gates=None, plan_sha=plan_sha,
        test_access_count=count, device=device, failure=failure, extras=extras, file_name=file_name,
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


def _open_stage(
    args: argparse.Namespace, stage: str, session: dict[str, Any], *, allow_spent: bool = False
) -> _StageRun:
    """The prelude of ``seed-refits`` and ``freeze``: a passing preflight in ``--run-dir``, then the checks that are cheap.

    ``--run-dir`` is required and must be an existing held-out run made from this plan. The plan git check, the plan/protocol
    agreement, the held-out inputs (split, test set, frozen set) and the read-only lock state are re-run; the lock count
    must still be 0 (exit 4 otherwise; the ``run`` stage passes ``allow_spent`` because a restart after the unlock meets
    count 1) and nothing here acquires or creates the lock.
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
    lock = check_lock_state(inputs, allow_spent=allow_spent)
    session["count"] = lock["access_count"]
    manifest = load_run_manifest(run_dir)
    return _StageRun(plan, plan_path, plan_sha, run_dir, inputs, lock, git_check, preflight_doc, manifest)


def _first_run_id(access: Mapping[str, Any]) -> str | None:
    """The run directory that made an access: ``first_run_id``, else the run of its first evaluation."""
    first = access.get("first_run_id")
    if isinstance(first, str):
        return first
    evaluations = access.get("evaluations")
    if isinstance(evaluations, list) and evaluations and isinstance(evaluations[0], Mapping):
        run_id = evaluations[0].get("run_id")
        return run_id if isinstance(run_id, str) else None
    return None


def _refuse_accessed_subject(inputs: HeldoutInputs, subject_sha: str, run_dir: Path, *, allow_restart: bool) -> None:
    """A frozen set that is already a recorded access is never evaluated from another run directory (exit 4, 16-35, D-07).

    Reads the lock through ``TestLock.accesses()`` only. ``allow_restart`` lets the run stage restart the incomplete
    publish of its OWN access (CR-02: the access was first made by this very run directory); the freeze never allows it.
    A code-only fix is ``--rerun`` in the run of that access, a model change needs a different frozen set.
    """
    lock = TestLock.from_cv_split_dict(inputs.split_mapping)
    for access in lock.accesses():
        if access.get("subject_sha256") != subject_sha:
            continue
        first = _first_run_id(access)
        if allow_restart and first == run_dir.name:
            return
        raise _fail(
            EXIT_TEST_REFUSED, "subject_already_accessed",
            f"This frozen set is already access {access.get('access_index')} of the held-out test (first run {first}); "
            "a code-only fix is --rerun --reason TEXT in that run and a model change needs a different frozen set. "
            "Nothing was accessed.",
            access_count=lock.access_count(),
        )


def _check_prepared_reason(
    stage_name: str, stage: _StageRun, args: argparse.Namespace, *, own_subject_sha: str | None = None
) -> None:
    """A run prepared with ``--new-test-access --reason`` keeps that pair at every later stage (exit 2, before the lock; 16-35).

    The run's ``preflight.json`` holds ``new_test_access``. With the flag the reason must equal the recorded one and the lock
    count (read only) must still equal ``lock_access_count_at_preparation``: two run directories prepared at the same count
    would otherwise record the same ``prepared_access_index`` while the second one becomes the next access. Without the
    flag a prepared run is refused. A run without that record is refused with the flag at ``seed-refits`` and ``freeze``;
    at ``run`` it keeps the earlier path (prepared before the first unlock, the flag decided by ``TestLock``).
    ``own_subject_sha`` (run stage) names the run's frozen subject: when the lock already holds it with this run directory
    as first run id, the count moved by this run's own access (the CR-02 restart) and is not a drift.
    """
    prepared = stage.preflight.get("new_test_access")
    if not args.new_test_access:
        if prepared is not None:
            raise _config_error(
                "This run was prepared for a new test access; repeat --new-test-access --reason with the reason of its preflight."
            )
        return
    if not isinstance(prepared, dict):
        if stage_name == "run":
            return
        raise _config_error(
            "This run was not prepared for a new test access; its preflight was made without --new-test-access --reason."
        )
    if prepared.get("reason") != args.reason:
        raise _config_error("The reason differs from the one its preflight recorded; repeat the reason of the preflight.")
    lock = TestLock.from_cv_split_dict(stage.inputs.split_mapping)
    now = lock.access_count()
    was = prepared.get("lock_access_count_at_preparation")
    if now == was:
        return
    if own_subject_sha is not None and any(
        a.get("subject_sha256") == own_subject_sha and _first_run_id(a) == stage.run_dir.name for a in lock.accesses()
    ):
        return
    raise _config_error(
        f"The held-out test was accessed {was} time(s) when this run was prepared and {now} time(s) now; "
        "prepare a new run directory."
    )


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
    _check_prepare_modes(args)
    if args.new_test_access:
        _check_new_access_reason(args.reason)
    stage = _open_stage(args, "seed-refits", session, allow_spent=args.new_test_access)
    _check_prepared_reason("seed-refits", stage, args)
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
                            **({"allow_spent_lock": True} if args.new_test_access else {}),  # 16-35: a prepared new access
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
    lock_after = check_lock_state(inputs, allow_spent=args.new_test_access)  # read-only again: nothing here moves the lock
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
    _check_prepare_modes(args)
    if args.new_test_access:
        _check_new_access_reason(args.reason)
    stage = _open_stage(args, "freeze", session, allow_spent=args.new_test_access)
    _check_prepared_reason("freeze", stage, args)
    try:
        return _freeze(stage, started, allow_spent=args.new_test_access)
    except CliError as exc:
        _record_stage_failure(stage.run_dir, exc, "freeze")
        raise


def _freeze(stage: _StageRun, started: float, *, allow_spent: bool = False) -> int:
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
    _refuse_accessed_subject(inputs, subject_sha, run_dir, allow_restart=False)  # 16-35: never the same subject twice
    _write_json_atomic(target, document)
    lock_after = check_lock_state(inputs, allow_spent=allow_spent)  # read-only again: the freeze never moves the lock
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


# --------------------------------------------------------------------------- run: the single unlock (D-02, D-07, D-12, D-14, D-28, D-29)
TEST_DIR = "test"
RUN_TMP_DIR = ".run_tmp"
METRICS_FILE = "metrics.json"
PREDICTIONS_FILE = "predictions.jsonl"
ATTENTION_FILE = "attention.h5"
ATTENTION_CHECKS_FILE = "attention_checks.json"
ATTENTION_ACCESS_FILE = "attention_access.json"
ATTENTION_CHECKS_SCHEMA = "heldout-attention-checks/1.0"
ARTIFACT_SCHEMAS = {
    "metrics.json": "heldout-metrics/1.0",
    "calibration.json": "heldout-calibration/1.0",
    "strata.json": "heldout-strata/1.0",
    "comparisons.json": "heldout-comparisons/1.0",
    "cv_vs_test.json": "heldout-cv-vs-test/1.0",
    "aux_metrics.json": "heldout-aux-metrics/1.0",
}
_MEMBER_KEY = re.compile(r"[A-Za-z0-9_.-]+")


def member_key(member_id: str) -> str:
    """The HDF5 group name of a member (D-14): ``:`` becomes ``__`` and only ``[A-Za-z0-9_.-]`` may remain (T-16-56)."""
    key = member_id.replace(":", "__")
    if not _MEMBER_KEY.fullmatch(key) or not key.strip("."):
        raise _mismatch("A member id holds characters that are not allowed in an attention.h5 group name.")
    return key


def run_label(honesty_level: str, n_patients: int, n_institutions: int, test_access_count: int) -> str:
    """The ``label`` of every run file (D-01): the held-out label from the counts for TRAINED-ON-REAL, else the SYNTHETIC banner.

    A synthetic run never carries the held-out wording (it is not an estimate of anything).
    """
    if honesty_level == "TRAINED-ON-REAL":
        return wording.held_out_label(n_patients, n_institutions, test_access_count)
    return wording.SYNTHETIC_FIXTURE_BANNER


def _read_access_set(stage: _StageRun, *, verify_freeze: bool = True) -> dict[str, Any]:
    """``test/test_access_set.json`` of the run, read from disk and never rebuilt (RESEARCH Pattern 4; T-16-52).

    A missing file is exit 2 ``frozen_set_missing`` (run ``--stage freeze`` first); a file that is not a
    ``heldout-access-set/1.0`` document, or whose subject differs from the ``subject_sha256`` the freeze recorded in the run
    manifest, is exit 3 ``frozen_set_mismatch``. ``verify_freeze=False`` skips the manifest comparison: the attention stage
    reads the document first and lets the lock decide whether its subject was ever accessed (D-39, exit 4), then calls
    :func:`_check_freeze_record`.
    """
    path = stage.run_dir / ACCESS_SET_FILE
    if not path.is_file():
        raise _fail(
            EXIT_CONFIG, "frozen_set_missing", "test/test_access_set.json is missing; run --stage freeze before --stage run."
        )
    try:
        document = _read_json_file(path)
    except (OSError, ValueError):
        raise _mismatch("test/test_access_set.json cannot be read.") from None
    if not isinstance(document, dict) or document.get("schema") != ACCESS_SET_SCHEMA:
        raise _mismatch(f"test/test_access_set.json is not a {ACCESS_SET_SCHEMA} document.")
    if verify_freeze:
        _check_freeze_record(stage, document)
    return document


def _check_freeze_record(stage: _StageRun, document: dict[str, Any]) -> None:
    """The subject of ``document`` must equal the ``subject_sha256`` the freeze recorded in the run manifest (exit 3)."""
    if subject_sha256(access_subject(document)) != stage.manifest.get("subject_sha256"):
        raise _mismatch("test/test_access_set.json differs from the subject the freeze recorded in the run manifest.")


def _frozen_members(stage: _StageRun, document: dict[str, Any]) -> list[Member]:
    """The live members in access-set order; the live subject must equal the frozen one, else exit 3 (T-16-52).

    ``enumerate_members`` re-reads the registry and the run directories; the access set rebuilt from them (only to compare,
    the subject that is used is always the one on disk) must be identical, so a model registered or a checkpoint changed
    after the freeze can never become a second access by accident.
    """
    members = enumerate_members(stage.inputs, stage.plan, stage.run_dir)
    live = access_subject(
        build_access_set(stage.inputs, stage.plan, members, stage.plan_sha256, created_at=document.get("created_at"))
    )
    if live != access_subject(document):
        raise _mismatch("The live members, aliases or recipes differ from the frozen access set; nothing was accessed.")
    by_id = {m.member_id: m for m in members}
    return [by_id[entry["member_id"]] for entry in document["members"]]


def _load_phase9_stats(inputs: HeldoutInputs) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    """``(comparisons.json, {variant: table5 row})`` of the Phase 9 ablation run (read only); exit 2 when unusable."""
    stats_dir = inputs.ablation_run_dir / "stats"
    try:
        comparisons = _read_json_file(stats_dir / "comparisons.json")
        table5 = _read_json_file(stats_dir / "table5.json")
        rows = {str(row["variant"]): row for row in table5["rows"]}
    except (OSError, ValueError, KeyError, TypeError):
        raise _config_error("The Phase 9 stats/comparisons.json and stats/table5.json cannot be read.") from None
    if not isinstance(comparisons, dict):
        raise _config_error("The Phase 9 stats/comparisons.json is not a mapping.")
    missing = [v for v in inputs.plan["members"]["frozen_variants"] if v not in rows]
    if missing:
        raise _config_error(f"The Phase 9 stats/table5.json has no row for {missing}.")
    return comparisons, rows


@dataclass
class ScoredMembers:
    """What :func:`score_members` returns: the prediction rows (member order, then slide id) and the predictors' own outputs."""

    rows: list[dict[str, Any]]
    predictions: dict[str, list[MemberPrediction]]
    device: str
    slide_ids: list[str]


def _prediction_row(
    member: Member, prediction: MemberPrediction, inputs: HeldoutInputs, class_names: Sequence[str]
) -> dict[str, Any]:
    """One ``heldout-prediction/1.0`` row (D-14); the temperature is applied, never fitted (D-17)."""
    sample = inputs.dataset.by_slide_id()[prediction.slide_id]
    logits = [float(v) for v in prediction.logits]
    calibrated = None
    if member.temperature is not None:
        calibrated = {
            name: float(p)
            for name, p in zip(class_names, apply_temperature(np.asarray([logits]), member.temperature)[0], strict=True)
        }
    return {
        "member_id": member.member_id,
        "variant_id": member.variant_id,
        "model_id": member.model_id,
        "weights_sha256_prefix": _short(member.weights_sha256),
        "slide_id": prediction.slide_id,
        "patient_key": inputs.dataset.patient_key(sample),
        "site_id": sample.site_id,
        "true_index": int(sample.label_index),
        "true_label": sample.class_label,
        "logits": logits,
        "probabilities": {name: float(p) for name, p in zip(class_names, prediction.probabilities, strict=True)},
        "temperature": member.temperature,
        "calibrated_probabilities": calibrated,
        "predicted_label": class_names[int(prediction.predicted_index)],
        "patch_count": int(prediction.patch_count),
        "bag_feature_key": prediction.bag_feature_key,
    }


def score_members(
    members: Sequence[Member], slide_ids: Sequence[str], inputs: HeldoutInputs, device: ResolvedDevice | str
) -> ScoredMembers:
    """Score every member on the identical ``slide_ids`` through the app path (:func:`predict_member`; D-11, D-12).

    ``members`` and ``slide_ids`` are explicit so the rehearsal on development slides (16-24) reuses this function. A member
    whose predictions do not cover exactly ``slide_ids`` is exit 6 ``slide_set_mismatch``; a bag problem is exit 6 with the
    typed reason. Rows come out in ``members`` order, then ``slide_id`` order. Nothing is fitted or selected here.
    """
    ordered_ids = sorted(slide_ids)
    class_names = list(inputs.task.class_names)
    chunk = int(inputs.plan["inference"].get("instance_chunk_size", 16384))
    rows: list[dict[str, Any]] = []
    predictions: dict[str, list[MemberPrediction]] = {}
    for member in members:
        if list(read_contract(member.checkpoint_dir).class_names) != class_names:
            raise _mismatch(f"{member.member_id}: the checkpoint's classes differ from the task's.")
        try:
            predicted = predict_member(
                member.checkpoint_dir, ordered_ids, processed_dir=processed_dir(), dataset=inputs.dataset,
                extractions=inputs.extraction_pins, device=device, instance_chunk_size=chunk, return_attention=True,
                allow_synthetic=inputs.allow_synthetic_fixture,
            )
        except BagResolutionError as exc:
            raise _fail(EXIT_MISSING_FEATURES, exc.reason_code, f"{member.member_id}: {exc.message}") from None
        if [p.slide_id for p in predicted] != ordered_ids:
            raise _fail(
                EXIT_MISSING_FEATURES, "slide_set_mismatch", f"{member.member_id}: not scored on exactly the requested slide set."
            )
        predictions[member.member_id] = predicted
        rows.extend(_prediction_row(member, p, inputs, class_names) for p in predicted)
    return ScoredMembers(rows=rows, predictions=predictions, device=_device_name(device), slide_ids=ordered_ids)


def _member_infos(access: Mapping[str, Any], rows_by_member: Mapping[str, list[dict[str, Any]]]) -> list[dict[str, Any]]:
    """Member metadata for the artifacts: the access set's entries, or (a rehearsal) derived from the rows themselves."""
    given = access.get("members")
    if given:
        return [dict(entry) for entry in given]
    infos = []
    for member_id, member_rows in rows_by_member.items():
        first = member_rows[0]
        infos.append({
            "member_id": member_id, "role": member_id.split(":", 1)[0], "variant_id": first["variant_id"],
            "model_id": first["model_id"], "aliases": [], "deployed": member_id == DEPLOYED_MEMBER_ID,
            "temperature": first["temperature"],
        })
    return infos


def compute_artifacts(
    prediction_rows: Sequence[Mapping[str, Any]], inputs: HeldoutInputs, plan: dict[str, Any], access: Mapping[str, Any]
) -> dict[str, dict[str, Any]]:
    """Every JSON artifact of the run from the prediction rows alone, over ONE shared bootstrap index list (D-15..D-21, D-28).

    ``access`` carries ``run_id``, ``test_access_count``, ``rerun_count``, ``subject_sha256``, ``honesty_level`` and
    optionally ``members`` (the access set's member entries plus ``temperature``). The bootstrap indices are generated once
    from the first member's rows and handed unchanged to every member and comparison. A temperature is only read from the
    rows, never fitted; the deployed card's own bands are the only bands used. Returns ``{file name: payload}`` for
    ``metrics.json`` (with the selective prediction), ``calibration.json``, ``strata.json``, ``comparisons.json``,
    ``cv_vs_test.json`` and ``aux_metrics.json``; each top level carries ``test_access_count``, ``rerun_count``,
    ``subject_sha256``, ``honesty_level`` and ``label`` (:func:`run_label`).
    """
    rows_by_member: dict[str, list[dict[str, Any]]] = {}
    for row in prediction_rows:
        rows_by_member.setdefault(str(row["member_id"]), []).append(dict(row))
    if not rows_by_member:
        raise _config_error("There are no prediction rows to aggregate.")
    reference = next(iter(rows_by_member.values()))
    for member_id, member_rows in rows_by_member.items():
        if [r["slide_id"] for r in member_rows] != [r["slide_id"] for r in reference]:
            raise _fail(EXIT_MISSING_FEATURES, "slide_set_mismatch", f"{member_id}: its rows cover another slide set.")
    names = list(inputs.task.class_names)
    metrics_cfg = plan["metrics"]
    boot = metrics_cfg["bootstrap"]
    positive = metrics_cfg.get("positive_class_for_auc", names[-1])
    alpha, ece_bins = metrics_cfg["wilson_alpha"], metrics_cfg["ece_bins"]
    infos = _member_infos(access, rows_by_member)
    frozen = [m for m in infos if m["role"] == "frozen"]
    n_patients = len(reference)
    n_institutions = len({r["site_id"] for r in reference})
    count = int(access["test_access_count"])
    label = run_label(str(access["honesty_level"]), n_patients, n_institutions, count)
    header = {
        "run_id": access["run_id"], "test_access_count": count, "rerun_count": int(access["rerun_count"]),
        "subject_sha256": access["subject_sha256"], "honesty_level": access["honesty_level"], "label": label,
    }

    def head(name: str) -> dict[str, Any]:
        return {"schema": ARTIFACT_SCHEMAS[name], **header}

    indices = heldout.shared_bootstrap_indices(reference, B=int(boot["B"]), seed=int(boot["seed"]))
    comparisons9, table5 = _load_phase9_stats(inputs)
    metadata = bias.load_acquisition_metadata(inputs.dataset, inputs.qc_csv_path)

    metric_members: dict[str, Any] = {}
    calibration_members: dict[str, Any] = {}
    strata_members: dict[str, Any] = {}
    cv_members: dict[str, Any] = {}
    for info in frozen:
        member_id = info["member_id"]
        member_rows = rows_by_member[member_id]
        temperature = info.get("temperature")
        scored = heldout.heldout_metrics(
            member_rows, names, indices=indices, wilson_alpha=alpha, ece_bins=ece_bins, temperature=temperature,
            positive_class=positive,
        )
        aliases = sorted(info.get("aliases") or [])
        metric_members[member_id] = {
            "member_id": member_id, "role": "frozen", "variant_id": info["variant_id"], "model_id": info["model_id"],
            "aliases": aliases, "registered": bool(aliases), "deployed": bool(info["deployed"]),
            "weights_sha256_prefix": member_rows[0]["weights_sha256_prefix"], **scored,
        }
        calibration_members[member_id] = heldout.calibration_on_test(
            member_rows, temperature, ece_bins=ece_bins, indices=indices, class_names=names
        )
        strata_members[member_id] = heldout.strata_metrics(
            member_rows, metadata, strata=plan["strata"], class_names=names, positive_class=positive
        )
        entry = heldout.cv_vs_test(
            table5[info["variant_id"]], scored, n_institutions=n_institutions, test_access_count=count,
            deployed=bool(info["deployed"]),
        )
        if header["honesty_level"] != "TRAINED-ON-REAL":
            entry["test"]["label"] = wording.SYNTHETIC_FIXTURE_BANNER  # a synthetic run is never a held-out estimate
        cv_members[info["variant_id"]] = entry

    deployed = [m for m in frozen if m["deployed"]]
    selective: dict[str, Any] | None = None
    if deployed:
        card = load_model_card(models_dir() / deployed[0]["model_id"])
        bands = card.get("confidence_bands") if isinstance(card, dict) else None
        selective = heldout.selective_prediction(
            bands, rows_by_member[deployed[0]["member_id"]], class_names=names, wilson_alpha=alpha
        )

    predictions_by_variant = {m["variant_id"]: rows_by_member[m["member_id"]] for m in frozen}
    comparisons = heldout.build_comparisons(
        predictions_by_variant, plan["comparisons"]["pairs"], comparisons9, indices=indices, class_names=names,
        positive_class=positive,
    )
    aux_members: dict[str, Any] = {}
    for info in infos:
        if info["role"] == "frozen":
            continue
        aux_members[info["member_id"]] = {
            "member_id": info["member_id"], "role": info["role"], "variant_id": info["variant_id"],
            "model_id": info["model_id"],
            **heldout.aux_metrics(rows_by_member[info["member_id"]], names, indices=indices, positive_class=positive),
        }
    return {
        "metrics.json": {
            **head("metrics.json"), "n_patients": n_patients, "n_institutions": n_institutions, "positive_class": positive,
            "class_names": names,
            "bootstrap": {
                "B": int(boot["B"]), "seed": int(boot["seed"]), "ci": boot["ci"], "n_boot": len(indices),
                "stratify_by": boot.get("stratify_by"), "cluster_by": boot.get("cluster_by"),
                "shared_by_every_member": True,
            },
            "deployed_member_id": deployed[0]["member_id"] if deployed else None,
            "members": metric_members, "selective_prediction": selective,
        },
        "calibration.json": {**head("calibration.json"), "members": calibration_members},
        "strata.json": {**head("strata.json"), "strata_fields": list(plan["strata"]), "members": strata_members},
        "comparisons.json": {**head("comparisons.json"), **comparisons},
        "cv_vs_test.json": {
            **head("cv_vs_test.json"), "deployed_member_id": deployed[0]["member_id"] if deployed else None,
            "shortcut_review_required": any(v["shortcut_review_required"] for v in cv_members.values()),
            "variants": cv_members,
        },
        "aux_metrics.json": {**head("aux_metrics.json"), "members": aux_members},
    }


def _identifier_check(payload: Any, what: str) -> None:
    """No TCGA barcode and no GDC UUID in an in-memory payload (R-28); exit 3 ``sanitisation_failed``, never echoing text."""
    findings = [f for f in privacy.scan_public_payload(payload) if f.kind in SCAN_IDENTIFIER_KINDS]
    if findings:
        kinds = sorted({str(f.kind) for f in findings})
        raise _fail(
            EXIT_INTEGRITY, "sanitisation_failed",
            f"{len(findings)} identifier finding(s) in {what} (kinds: {', '.join(kinds)}).",
        )


def write_attention_h5(path: Path, scored: ScoredMembers, inputs: HeldoutInputs) -> None:
    """``attention.h5`` (D-14): ``/<member_key>/<slide_id>`` with ``attention`` float32 [N] (row i = manifest row i) and,
    for ``frozen:V4`` only, ``channel_gate_mean`` [N, B]; attrs ``patch_count``, ``extraction_id``, ``patient_key``."""
    by_id = inputs.dataset.by_slide_id()
    keys: dict[str, str] = {}
    attrs: list[dict[str, Any]] = []
    for member_id in scored.predictions:
        key = member_key(member_id)
        if key in keys.values():
            raise _mismatch("Two member ids map to the same attention.h5 group name.")
        keys[member_id] = key
    path.parent.mkdir(parents=True, exist_ok=True)
    with h5py.File(path, "w") as handle:
        for member_id, predicted in scored.predictions.items():
            group = handle.create_group(keys[member_id])
            for prediction in predicted:
                if prediction.attention is None:
                    raise _config_error("A member was scored without its attention.")
                entry = group.create_group(prediction.slide_id)
                entry.create_dataset("attention", data=np.asarray(prediction.attention, dtype=np.float32))
                if member_id == DEPLOYED_MEMBER_ID and prediction.channel_gate_mean is not None:
                    entry.create_dataset("channel_gate_mean", data=np.asarray(prediction.channel_gate_mean, dtype=np.float32))
                values = {
                    "patch_count": int(prediction.patch_count), "extraction_id": prediction.extraction_id or "",
                    "patient_key": inputs.dataset.patient_key(by_id[prediction.slide_id]),
                }
                entry.attrs.update(values)
                attrs.append(values)
    _identifier_check(attrs, "the attention.h5 attributes")


def _write_jsonl_strict(path: Path, rows: Sequence[Mapping[str, Any]]) -> None:
    """The prediction rows as JSON lines through ``cv_common.write_jsonl_atomic``, after a strict (no NaN) and path-free check."""
    for row in rows:
        json.dumps(row, allow_nan=False)
    assert_no_absolute_paths(list(rows), where=path.name)
    cv_common.write_jsonl_atomic(path, [dict(row) for row in rows])


def publish_outputs(
    run_dir: Path, artifacts: Mapping[str, Any], *, target_rel: str = TEST_DIR
) -> list[str]:
    """Write ``artifacts`` under ``<target_rel>/.run_tmp`` and move them into ``<target_rel>`` with ``metrics.json`` LAST.

    A value is a JSON payload (``*.json``), a list of rows (``*.jsonl``) or a callable taking the destination path
    (``*.h5``). All files are written and scanned (barcode / UUID profile, absolute paths) in the staging directory first, so
    a finding publishes nothing; "outputs exist" is ``metrics.json`` being present, so a crash before the last move leaves a
    state the same stage restarts from (RESEARCH Pattern 3; T-16-54). Returns the published file names in order.
    """
    target = Path(run_dir) / target_rel
    staging = target / RUN_TMP_DIR
    order = [name for name in artifacts if name != METRICS_FILE] + ([METRICS_FILE] if METRICS_FILE in artifacts else [])
    shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir(parents=True)
    try:
        for name in order:
            payload = artifacts[name]
            path = staging / name
            try:
                if name.endswith(".jsonl"):
                    _write_jsonl_strict(path, payload)
                elif name.endswith(".h5"):
                    payload(path)
                else:
                    _write_json_atomic(path, payload)
            except PathLeakError:
                raise _fail(EXIT_INTEGRITY, "sanitisation_failed", f"{name} holds an absolute path.") from None
        report = scan_run_dir(staging, check_test_ids=False)
        if report["identifier_hits"]:
            kinds = sorted({h["kind"] for h in report["identifier_hits"]})
            raise _fail(
                EXIT_INTEGRITY, "sanitisation_failed",
                f"{len(report['identifier_hits'])} identifier finding(s) in the run outputs (kinds: {', '.join(kinds)}); "
                "nothing was published.",
            )
        for name in order:
            os.replace(staging / name, target / name)
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    return order


def _check_first_access(inputs: HeldoutInputs, *, confirm: bool) -> None:
    """The first TRAINED-ON-REAL access needs ``--confirm-unlock`` (D-07, T-16-53); exit 4, read only.

    ``TestLock.acquire`` refuses the same case, but it logs the refusal into (and creates) the lock file. Refusing here, from
    the read-only count, keeps the lock absent until the access is really intended.
    """
    if inputs.honesty_level == "TRAINED-ON-REAL" and not confirm:
        lock = TestLock.from_cv_split_dict(inputs.split_mapping)
        if lock.access_count() == 0:
            raise _fail(
                EXIT_TEST_REFUSED, "first_access_requires_confirmation",
                "The first access to the held-out test needs --confirm-unlock; nothing was accessed.", access_count=0,
            )


def _check_bags(members: Sequence[Member], inputs: HeldoutInputs) -> None:
    """Resolve every member's bag set on the test slides BEFORE the lock (D-11, D-40); manifests only, nothing is scored.

    A missing or misaligned part is exit 6 ``missing_test_features`` / ``misaligned_features`` (``BagResolutionError``); a
    member whose resolved slides are not exactly the split's test slides is exit 6 ``slide_set_mismatch``, so all members
    are always scored on the identical set. The attention group names are validated here too (T-16-56).
    """
    expected = sorted(inputs.test_ids)
    keys: set[str] = set()
    for member in members:
        key = member_key(member.member_id)
        if key in keys:
            raise _mismatch("Two member ids map to the same attention.h5 group name.")
        keys.add(key)
        contract = read_contract(member.checkpoint_dir)
        try:
            bags = resolve_member_bags(
                contract, expected, processed_dir=processed_dir(), dataset=inputs.dataset, extractions=inputs.extraction_pins
            )
        except BagResolutionError as exc:
            raise _fail(EXIT_MISSING_FEATURES, exc.reason_code, f"{member.member_id}: {exc.message}") from None
        if sorted(bag.slide_id for bag in bags) != expected:
            raise _fail(
                EXIT_MISSING_FEATURES, "slide_set_mismatch",
                f"{member.member_id}: {len(bags)} of {len(expected)} test slides resolved; every member needs the identical set.",
            )


def _acquire_access(
    inputs: HeldoutInputs, subject: dict[str, Any], run_id: str, *, confirm: bool, session: dict[str, Any],
    new_access: bool = False, reason: str | None = None,
) -> TestAccessGrant:
    """The one lock access of a run under the frozen subject (D-07); a refusal is exit 4 with its ``reason_code``.

    ``new_access`` and ``reason`` are the ``--new-test-access --reason`` pair (16-20): ``TestLock`` itself decides, refuses
    a different subject without them (``new_test_access_requires_reason``) or with a short reason (``reason_too_short``) and
    logs the refusal. The same subject is never a new access, whatever the flags say.
    """
    lock = TestLock.from_cv_split_dict(inputs.split_mapping)
    try:
        grant = lock.acquire(
            subject, subject_kind="heldout_access_set", run_id=run_id, honesty_level=inputs.honesty_level,
            protocol_sha256=inputs.protocol_sha256, new_access=new_access, reason=reason, confirm_first_access=confirm,
        )
    except TestAccessRefused as exc:
        session["count"] = exc.access_count
        raise _fail(EXIT_TEST_REFUSED, exc.reason_code, str(exc), access_count=exc.access_count) from None
    except LockBusyError:
        raise _fail(
            EXIT_TEST_REFUSED, "test_lock_busy", "The held-out test lock is held by another process; nothing was accessed."
        ) from None
    session["access_recorded"] = True  # from here on an unexpected error is a post-unlock failure (CR-02)
    return grant


SCORED_ROWS_FILE = ".scored.jsonl"


def _dry_run_rows(members: Sequence[Member], inputs: HeldoutInputs) -> list[dict[str, Any]]:
    """Prediction rows of every member on the test slides built from the labels alone, never from a model (CR-02).

    The true class gets the larger logit, except on every fourth slide where the next class does, so both outcomes occur.
    Only the dry run before the lock reads them; they are never written into the run.
    """
    class_names = list(inputs.task.class_names)
    n_classes = len(class_names)
    by_id = inputs.dataset.by_slide_id()
    rows: list[dict[str, Any]] = []
    for member in members:
        for position, slide_id in enumerate(sorted(inputs.test_ids)):
            truth = int(by_id[slide_id].label_index)
            winner = (truth + 1) % n_classes if position % 4 == 3 else truth
            logits = np.zeros(n_classes, dtype=np.float32)
            logits[winner] = 1.5
            probabilities = np.exp(logits) / np.exp(logits).sum()
            prediction = MemberPrediction(
                slide_id=slide_id, logits=logits, probabilities=probabilities.astype(np.float32), predicted_index=winner,
                attention=None, channel_gate_mean=None, patch_count=1, bag_feature_key="dry_run", extraction_id=None,
            )
            rows.append(_prediction_row(member, prediction, inputs, class_names))
    return rows


def _post_unlock_dry_run(
    stage: _StageRun, document: dict[str, Any], members: Sequence[Member], *, rerun_count: int = 0
) -> None:
    """Everything that is first read after the lock, run once BEFORE it (CR-02): nothing is accessed and nothing is kept.

    ``compute_artifacts`` (the QC metadata, the deployed card, every ``heldout.*`` aggregation) and ``publish_outputs``
    (strict JSON, no absolute path, the identifier scan) run on label-derived rows into a throw-away directory. A failure
    here is a refusal before the access is spent; the same failure after the acquire would burn the single access and leave no
    result. Any non-tabled error is exit 2 ``config_invalid`` naming only the exception type.
    """
    inputs, plan = stage.inputs, stage.plan
    count = max(TestLock.from_cv_split_dict(inputs.split_mapping).access_count(), 1)
    access = {
        "run_id": stage.run_dir.name, "test_access_count": count, "rerun_count": rerun_count,
        "subject_sha256": subject_sha256(access_subject(document)), "honesty_level": inputs.honesty_level,
        "members": [{**entry, "temperature": m.temperature} for entry, m in zip(document["members"], members, strict=True)],
    }
    rows = _dry_run_rows(members, inputs)
    try:
        artifacts: dict[str, Any] = {PREDICTIONS_FILE: rows, **compute_artifacts(rows, inputs, plan, access)}
        with tempfile.TemporaryDirectory(prefix="heldout_dry_run_") as scratch:
            (Path(scratch) / TEST_DIR).mkdir()
            publish_outputs(Path(scratch), artifacts, target_rel=TEST_DIR)
    except CliError:
        raise
    except Exception as exc:  # noqa: BLE001 - any failure here is a refusal before the lock, never a traceback after it
        detail = f" ({Path(exc.filename).name})" if isinstance(exc, OSError) and exc.filename else ""
        raise _config_error(
            f"The pre-lock dry run of the result artifacts failed with {type(exc).__name__}{detail}; "
            "nothing was accessed. Fix the input (the QC CSV, the deployed card or the label data) first."
        ) from None


_RERUN_DIR = re.compile(r"rerun_([1-9][0-9]*)")
_GIT_COMMIT = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")


def _check_run_modes(args: argparse.Namespace) -> None:
    """The flag combinations of ``--stage run`` (exit 2 ``config_invalid``; nothing is read yet).

    ``--rerun`` (a code-only fix, D-02) and ``--new-test-access`` (a model change, D-07) exclude each other; ``--reason``
    belongs to exactly those two; a rerun is never a first access, so ``--confirm-unlock`` does not apply to it and a rerun
    without ``--reason`` is refused.
    """
    if args.rerun and args.new_test_access:
        raise _config_error(
            "--rerun and --new-test-access exclude each other: a rerun never changes the model, a new access always does."
        )
    if args.rerun and args.confirm_unlock:
        raise _config_error("--rerun is never a first access; --confirm-unlock does not apply to it.")
    if args.reason is not None and not (args.rerun or args.new_test_access):
        raise _config_error("--reason belongs to --rerun or --new-test-access.")
    if args.rerun and args.reason is None:
        raise _config_error("--rerun needs --reason TEXT (at least 10 non-space characters).")


def _check_reason(reason: str | None) -> str:
    """The rerun reason: at least ``MIN_REASON_CHARS`` non-space characters, else exit 4 ``reason_too_short`` (D-07)."""
    text = reason or ""
    if len("".join(text.split())) < MIN_REASON_CHARS:
        raise _fail(
            EXIT_TEST_REFUSED, "reason_too_short",
            f"The reason needs at least {MIN_REASON_CHARS} non-space characters.",
        )
    return text


def _completed_reruns(run_dir: Path) -> list[int]:
    """The ``n`` of every ``test/rerun_<n>/`` that holds a published rerun, ascending.

    A run rerun is published when its ``metrics.json`` exists (it is moved last), an attention rerun (16-21) when its
    ``attention_checks.json`` exists; both share one numbering, so a rerun directory never has two owners.
    """
    found: list[int] = []
    for child in (run_dir / TEST_DIR).iterdir() if (run_dir / TEST_DIR).is_dir() else []:
        match = _RERUN_DIR.fullmatch(child.name)
        if match and child.is_dir() and ((child / METRICS_FILE).is_file() or (child / ATTENTION_CHECKS_FILE).is_file()):
            found.append(int(match.group(1)))
    return sorted(found)


def _code_changes(since_commit: Any) -> tuple[str, list[str]]:
    """``(HEAD commit, files changed since since_commit)`` for ``reruns[]`` (D-02; T-16-67).

    Fixed argv, no shell: the two commits are checked to be full hex hashes before they reach git, and the names come back
    NUL separated (``-z``). A missing or unusable commit exits 2 ``config_invalid`` (the diff cannot be disclosed).
    """
    head = git_state().get("commit")
    if not (isinstance(since_commit, str) and _GIT_COMMIT.fullmatch(since_commit)):
        raise _config_error("The lock records no usable git commit for this access, so the files changed cannot be listed.")
    if not (isinstance(head, str) and _GIT_COMMIT.fullmatch(head)):
        raise _config_error("The current git commit cannot be determined, so the files changed cannot be listed.")
    try:
        done = subprocess.run(
            ["git", "diff", "--name-only", "-z", since_commit, head, "--"],
            cwd=str(repo_root()), capture_output=True, text=True, timeout=60, check=False,
        )
    except (OSError, subprocess.SubprocessError):
        raise _config_error("git diff failed; the files changed since the access cannot be listed.") from None
    if done.returncode != 0:
        raise _config_error("git diff failed; the files changed since the access cannot be listed.")
    return head, sorted(name for name in done.stdout.split("\0") if name)


def run_run_stage(args: argparse.Namespace, session: dict[str, Any] | None = None) -> int:
    """``--stage run``: the single unlock (D-02, D-07, D-09, D-12, D-14, D-28, D-29), its reruns and a reasoned new access.

    Needs a passing preflight and ``test/test_access_set.json`` in ``--run-dir``. Order: the cheap checks (frozen access set
    read from disk, outputs absent, live members equal to the frozen ones) -> the device (``--device cuda`` opens
    ``gpu_session`` first) -> ``TestLock.acquire`` under the frozen subject -> :func:`score_members` ->
    :func:`compute_artifacts` -> ``test/test_access.json`` -> :func:`publish_outputs` (``metrics.json`` last) -> the
    run-directory scan -> the manifest rewrite. A crash after the acquire leaves no ``test/metrics.json`` and the same
    command restarts under the same subject (``is_new`` false, count unchanged).

    ``--rerun --reason TEXT`` (D-02, a code-only fix) recomputes into ``test/rerun_<n>/`` under the SAME access (see
    :func:`_rerun`); ``--new-test-access --reason TEXT`` (D-07) evaluates a different frozen set, in a run directory of its
    own, as a counted second access. A second access or a rerun is never presented as the first: both are counted, labelled
    and listed.
    """
    started = time.monotonic()
    session = session if session is not None else {}
    _check_run_modes(args)
    stage = _open_stage(args, "run", session, allow_spent=True)
    try:
        if args.rerun:
            return _rerun(args, stage, session, started)
        return _unlock(args, stage, session, started)
    except CliError as exc:
        _record_stage_failure(stage.run_dir, exc, "run")
        raise
    except Exception as exc:  # noqa: BLE001 - CR-02: an unexpected error after the lock recorded the access is never a bare traceback
        if not session.get("access_recorded"):
            raise
        failure = _fail(
            EXIT_INTEGRITY, "post_unlock_failed",
            f"{type(exc).__name__} after the lock recorded the access; no result was published and the access stays spent "
            "(count unchanged). Fix the cause and repeat the same command: it restarts under the same subject, scores "
            "again and discloses the restart.",
        )
        _record_stage_failure(stage.run_dir, failure, "run")
        raise failure from None


def _access_mapping(
    stage: _StageRun, document: dict[str, Any], members: Sequence[Member], grant: TestAccessGrant, rerun_count: int
) -> dict[str, Any]:
    """The ``access`` mapping :func:`compute_artifacts` reads: the lock's current count, the rerun number, the frozen members."""
    return {
        "run_id": stage.run_dir.name, "test_access_count": grant.test_access_count, "rerun_count": rerun_count,
        "subject_sha256": grant.subject_sha256, "honesty_level": stage.inputs.honesty_level,
        "members": [{**entry, "temperature": m.temperature} for entry, m in zip(document["members"], members, strict=True)],
    }


def _publish_scored(
    stage: _StageRun, scored: ScoredMembers, access: Mapping[str, Any], grant: TestAccessGrant, *,
    target_rel: str, record_relpath: str | None,
) -> tuple[list[str], dict[str, Any]]:
    """Artifacts, the access record (through the one writer) and the atomic publish into ``target_rel``; then the scan.

    The raw rows are written to ``<target_rel>/.scored.jsonl`` first (CR-02): from the scoring on, the access is spent, and an
    error in the artifacts or the publish must not discard what the models produced. The file is removed once the rows are
    published as ``predictions.jsonl``; a restart reads its checksum into the deviation that discloses the restart.
    """
    inputs, plan, run_dir = stage.inputs, stage.plan, stage.run_dir
    scored_path = run_dir / target_rel / SCORED_ROWS_FILE
    _write_jsonl_strict(scored_path, scored.rows)
    artifacts: dict[str, Any] = {PREDICTIONS_FILE: scored.rows}
    artifacts[ATTENTION_FILE] = lambda path: write_attention_h5(path, scored, inputs)
    artifacts.update(compute_artifacts(scored.rows, inputs, plan, access))
    if record_relpath is None:
        write_test_access_record(run_dir, grant)
    else:
        write_test_access_record(run_dir, grant, relpath=record_relpath)
    published = publish_outputs(run_dir, artifacts, target_rel=target_rel)
    scored_path.unlink(missing_ok=True)
    report = scan_run_dir(run_dir, check_test_ids=False)
    if report["identifier_hits"]:
        raise _fail(
            EXIT_INTEGRITY, "sanitisation_failed",
            f"{len(report['identifier_hits'])} identifier finding(s) in the run directory after the unlock.",
        )
    return published, report


def _unlock(args: argparse.Namespace, stage: _StageRun, session: dict[str, Any], started: float) -> int:
    inputs, plan, run_dir = stage.inputs, stage.plan, stage.run_dir
    _check_honesty(stage)
    document = _read_access_set(stage)
    if (run_dir / TEST_DIR / METRICS_FILE).exists():
        if args.new_test_access:
            raise _config_error(
                "--new-test-access is refused in a run directory that already has access outputs; "
                "a model change is evaluated in a new run directory."
            )
        raise _fail(
            EXIT_CONFIG, "outputs_exist_without_rerun",
            "test/metrics.json already exists; the unlock outputs are never overwritten "
            "(a code-only fix is recomputed with --rerun --reason).",
        )
    members = _frozen_members(stage, document)
    _load_phase9_stats(inputs)
    subject = access_subject(document)
    subject_sha = subject_sha256(subject)
    _refuse_accessed_subject(inputs, subject_sha, run_dir, allow_restart=True)  # 16-35; the CR-02 restart is unchanged
    _check_prepared_reason("run", stage, args, own_subject_sha=subject_sha)
    if args.new_test_access and args.reason:
        _scan_reason(args.reason)  # the length rule stays with TestLock; the privacy scan comes before the acquire (T-16-124)
    device = args.device or plan["inference"]["device"]
    if args.new_test_access and TestLock.from_cv_split_dict(inputs.split_mapping).access_count() == 0:
        raise _config_error(
            "--new-test-access needs a recorded first access to be new against; the first access is made "
            "without it (with --confirm-unlock on real data)."
        )
    _check_first_access(inputs, confirm=args.confirm_unlock)
    _check_bags(members, inputs)  # every refusal that needs no lock comes before it: bags, then the GPU, then acquire
    _post_unlock_dry_run(stage, document, members)  # CR-02: what is first read after the lock is read once before it

    first_attempt_rows = run_dir / TEST_DIR / SCORED_ROWS_FILE
    first_attempt_sha = _sha256_bytes(first_attempt_rows.read_bytes()) if first_attempt_rows.is_file() else None
    with _inference_device(device, run_id=run_dir.name, lease_timeout=args.lease_timeout, purpose="heldout_eval") as resolved:
        grant = _acquire_access(
            inputs, subject, run_dir.name, confirm=args.confirm_unlock, session=session,
            new_access=args.new_test_access, reason=args.reason,
        )
        session["count"] = grant.test_access_count
        restart: list[dict[str, Any]] = []
        if not grant.is_new:  # no metrics.json yet and the subject is already accessed: this restarts an incomplete publish
            restart.append({
                "kind": "unlock_restarted", "decision": "D-02", "reason": "incomplete_publish",
                "message": "the unlock restarted after an incomplete publish; the test was scored again under the same access",
                "code_commit": git_state().get("commit"), "created_at": _now_iso(),
                "first_attempt_rows_sha256": first_attempt_sha,
            })
        unlocked = {
            "status": "unlocked", "test_access_count": grant.test_access_count, "test_set_sha256": grant.test_set_sha256,
            "access_index": grant.access_index, "subject_sha256": grant.subject_sha256, "is_new": grant.is_new,
        }
        if grant.reason:
            unlocked["reason"] = grant.reason
        # the ledger follows the lock at once: a crash from here on leaves a manifest that says the access is spent
        _write_stage_manifest(
            run_dir, inputs, stage="run", status="running", test_access=unlocked, deviations=restart,
            extra={"lock_file_sha256_after": grant.lock_file_sha256_after},
        )
        scored = score_members(members, inputs.test_ids, inputs, resolved)
    access = _access_mapping(stage, document, members, grant, 0)
    published, report = _publish_scored(stage, scored, access, grant, target_rel=TEST_DIR, record_relpath=None)
    seconds = round(time.monotonic() - started, 3)
    outputs = {name: _sha256_bytes((run_dir / TEST_DIR / name).read_bytes()) for name in published}
    run_record = {
        "file": TEST_DIR, "outputs": outputs, "is_new": grant.is_new, "access_index": grant.access_index,
        "n_members": len(members), "n_slides": len(scored.slide_ids), "n_predictions": len(scored.rows),
        "deployed_member_id": document["deployed_member_id"], "device": scored.device,
        "scan": {"files_scanned": report["files_scanned"], "clean": report["clean"]},
    }
    _write_stage_manifest(
        run_dir, inputs, stage="run", status="completed", test_access=unlocked,
        models=[
            {k: entry[k] for k in ("member_id", "role", "variant_id", "model_id", "weights_sha256", "contract_sha256")}
            for entry in document["members"]
        ],
        gpu_lease={"mode": "not_required"} if scored.device == "cpu" else {"mode": "on", "purpose": "heldout_eval"},
        extra={
            "test_lock": {"task_id": grant.task_id, "test_set_sha256": grant.test_set_sha256, "lock_file_rel": grant.lock_file_rel},
            "lock_file_sha256_after": grant.lock_file_sha256_after, "device": scored.device,
            "torch_threads": torch_threads(), "run": run_record, "stage_seconds": {"run": seconds},
        },
    )
    print(json.dumps({
        "run_id": run_dir.name,
        "run_dir": relative_to_repo(run_dir),
        "stage": "run",
        "status": "pass",
        "honesty_level": inputs.honesty_level,
        "subject_sha256": subject_sha,
        "is_new": grant.is_new,
        "access_index": grant.access_index,
        "test_access_count": grant.test_access_count,
        "rerun_count": 0,
        "n_members": len(members),
        "n_slides": len(scored.slide_ids),
        "n_predictions": len(scored.rows),
        "outputs": published,
        "device": scored.device,
        "torch_threads": torch_threads(),
        "resolved_paths": resolved_paths_summary(
            run_dir=run_dir, plan=stage.plan_path, cv_split=inputs.split_path, frozen_set=inputs.frozen_set_path,
            eval_locks=eval_locks_dir(), experiments_runs=experiments_runs_dir(),
        ),
    }, indent=2))
    return EXIT_OK


def _rerun(args: argparse.Namespace, stage: _StageRun, session: dict[str, Any], started: float) -> int:
    """``--stage run --rerun --reason TEXT``: a code-only fix recomputed under the SAME access (D-02, T-16-64, T-16-65).

    The run must already have its access-1 outputs and its subject must be a recorded access of the lock (else exit 4
    ``no_recorded_access``; nothing is logged). The frozen access set and the seed-refit checkpoints on disk are reused,
    never re-frozen or retrained, so ``acquire`` returns ``is_new`` false and the count does not move; it appends one more
    evaluation to that access. Every output goes to ``test/rerun_<n>/`` (``n`` = 1, 2, ... in order, ``rerun_count`` = ``n``
    in each file, the access record at ``test/rerun_<n>/test_access.json`` through the one writer) and the access-1 files are
    never touched. ``run_manifest.reruns[]`` gets ``{n, stage, reason, code_commit, files_changed, created_at}`` with the
    files changed between the commit recorded at the access and HEAD (fixed-argv ``git diff --name-only``). The reason needs
    at least ten non-space characters (exit 4 ``reason_too_short``).
    """
    inputs, plan, run_dir = stage.inputs, stage.plan, stage.run_dir
    _check_honesty(stage)
    document = _read_access_set(stage)
    if not (run_dir / TEST_DIR / METRICS_FILE).is_file():
        raise _config_error("--rerun needs the access-1 outputs of this run directory; run --stage run first.")
    reason = _check_reason(args.reason)
    done = _completed_reruns(run_dir)
    if done != list(range(1, len(done) + 1)):
        raise _config_error("The test/rerun_<n>/ directories of this run are not numbered 1, 2, ... in order.")
    n = len(done) + 1
    members = _frozen_members(stage, document)
    _load_phase9_stats(inputs)
    subject = access_subject(document)
    subject_sha = subject_sha256(subject)
    lock = TestLock.from_cv_split_dict(inputs.split_mapping)
    recorded = [a for a in lock.accesses() if a.get("subject_sha256") == subject_sha]
    if not recorded:
        raise _fail(
            EXIT_TEST_REFUSED, "no_recorded_access",
            "The frozen subject of this run has no recorded access in the lock; a rerun re-evaluates a recorded access only "
            "(a different model set is --new-test-access in a new run directory).",
            access_count=lock.access_count(),
        )
    code_commit, files_changed = _code_changes(recorded[0].get("git_commit"))
    device = args.device or plan["inference"]["device"]
    _check_bags(members, inputs)
    _post_unlock_dry_run(stage, document, members, rerun_count=n)  # CR-02

    target_rel = f"{TEST_DIR}/rerun_{n}"
    entry = {
        "n": n, "stage": "run", "reason": reason, "code_commit": code_commit, "files_changed": files_changed,
        "created_at": _now_iso(),
    }
    with _inference_device(device, run_id=run_dir.name, lease_timeout=args.lease_timeout, purpose="heldout_eval") as resolved:
        grant = _acquire_access(inputs, subject, run_dir.name, confirm=False, session=session)
        session["count"] = grant.test_access_count
        if grant.is_new:  # impossible after the recorded-access check; never present a new access as a rerun
            raise _fail(
                EXIT_TEST_REFUSED, "new_test_access_requires_reason", "The rerun created a new access; this must never happen.",
                access_count=grant.test_access_count,
            )
        prior = load_run_manifest(run_dir)
        reruns = [r for r in (prior.get("reruns") or []) if r.get("n") != n] + [entry]
        spent = {**(prior.get("test_access") or {}), "test_access_count": grant.test_access_count}
        # the rerun is disclosed at once: a crash from here on leaves the evaluation in the lock AND this entry in the manifest
        _write_stage_manifest(
            run_dir, inputs, stage="run", status="running", test_access=spent,
            extra={"reruns": reruns, "lock_file_sha256_after": grant.lock_file_sha256_after},
        )
        scored = score_members(members, inputs.test_ids, inputs, resolved)
    access = _access_mapping(stage, document, members, grant, n)
    (run_dir / target_rel).mkdir(parents=True, exist_ok=True)
    published, report = _publish_scored(
        stage, scored, access, grant, target_rel=target_rel, record_relpath=f"{target_rel}/test_access.json"
    )
    seconds = round(time.monotonic() - started, 3)
    _write_stage_manifest(
        run_dir, inputs, stage="run", status="completed", test_access=spent,
        gpu_lease={"mode": "not_required"} if scored.device == "cpu" else {"mode": "on", "purpose": "heldout_eval"},
        extra={
            "reruns": reruns, "lock_file_sha256_after": grant.lock_file_sha256_after, "device": scored.device,
            "torch_threads": torch_threads(), "stage_seconds": {f"rerun_{n}": seconds},
        },
    )
    print(json.dumps({
        "run_id": run_dir.name,
        "run_dir": relative_to_repo(run_dir),
        "stage": "run",
        "status": "pass",
        "rerun": n,
        "honesty_level": inputs.honesty_level,
        "subject_sha256": subject_sha,
        "is_new": grant.is_new,
        "access_index": grant.access_index,
        "test_access_count": grant.test_access_count,
        "rerun_count": n,
        "code_commit": code_commit,
        "files_changed": files_changed,
        "n_members": len(members),
        "n_slides": len(scored.slide_ids),
        "n_predictions": len(scored.rows),
        "outputs": published,
        "output_dir": target_rel,
        "device": scored.device,
        "scan": {"files_scanned": report["files_scanned"], "clean": report["clean"]},
        "resolved_paths": resolved_paths_summary(
            run_dir=run_dir, plan=stage.plan_path, cv_split=inputs.split_path, frozen_set=inputs.frozen_set_path,
            eval_locks=eval_locks_dir(), experiments_runs=experiments_runs_dir(),
        ),
    }, indent=2))
    return EXIT_OK


# --------------------------------------------------------------------------- attention: the held-out attention checks (D-22..D-26, D-39)
ATTENTION_PURPOSE = "heldout_attention"
ATTENTION_CAVEATS = (
    "attention is not explanation (Jain & Wallace 2019)",
    "association, not localisation",
    "TCGA DX slides have no region annotations, so no localisation accuracy is claimed",
    "the top-k gallery is not pathologist-reviewed",
)
ATTENTION_DELETION_WORDING = (
    "a larger drop for top-attended patches is consistent with reliance on them; it does not validate localisation"
)
_DELETION_SCORE = "predicted_class_probability_raw"
_FOLD_MEMBER = re.compile(r"fold:(?P<variant>[A-Za-z0-9_]+):r(?P<repeat>[0-9]+)f(?P<fold>[0-9]+)")
ATTENTION_RNG_SCHEME = (
    "Randomisation (D-23 as amended 2026-10-19): the Phase 10 library scheme, with cumulative stages, the seed + stage index "
    "per stage and each stage resetting its own module.modules(); the 20 recipes rand:<parent>:<stage>:<seed> describe it. "
    "Deletion (D-24 as amended 2026-10-19): the random baseline keeps the Phase 10 library RNG, numpy "
    "default_rng((seed, q)) shared across slides, with the mean taken over the random draws."
)


@dataclass(frozen=True)
class AttentionSettings:
    """``plan.attention`` validated for the attention stage (D-22..D-26): what to compute, never which recipes (frozen)."""

    variants: tuple[str, ...]
    levels: dict[str, str]
    flag_abs_rho: float
    flag_stage: str
    qs: tuple[int, ...]
    n_random: int
    deletion_seed: int
    topk_fraction: float
    fold: bool
    seed: bool
    channel_gate: bool
    boot_B: int
    boot_seed: int


def attention_settings(plan: dict[str, Any]) -> AttentionSettings:
    """The plan's attention block as the stage uses it; a malformed block exits 2 ``config_invalid``."""
    attention = plan["attention"]
    randomisation = attention.get("randomisation") if isinstance(attention, dict) else None
    deletion = attention.get("deletion") if isinstance(attention, dict) else None
    stability = attention.get("stability") if isinstance(attention, dict) else None
    variants = attention.get("variants") if isinstance(attention, dict) else None
    if (
        not isinstance(randomisation, dict) or not isinstance(deletion, dict) or not isinstance(stability, dict)
        or not isinstance(variants, list) or not variants
    ):
        raise _config_error("The plan attention block needs variants, randomisation, deletion and stability.")
    levels = randomisation.get("levels")
    if not isinstance(levels, dict) or not levels or any(stage not in CASCADE_STAGES for stage in levels.values()):
        raise _config_error("The plan attention.randomisation.levels must map level names to cascade stages.")
    flag_level = randomisation.get("flag_level")
    flag_abs_rho = randomisation.get("flag_median_abs_rho_ge")
    if flag_level not in levels or isinstance(flag_abs_rho, bool) or not isinstance(flag_abs_rho, (int, float)):
        raise _config_error("The plan attention.randomisation needs flag_level (a level) and flag_median_abs_rho_ge (a number).")
    fraction = stability.get("topk_fraction")
    if isinstance(fraction, bool) or not isinstance(fraction, (int, float)) or not 0.0 < float(fraction) <= 1.0:
        raise _config_error("The plan attention.stability.topk_fraction must be a number in (0, 1].")
    qs, draws, seed = deletion.get("q_percent"), deletion.get("random_draws"), deletion.get("seed")
    if (
        not isinstance(qs, list) or not qs or not all(isinstance(q, int) and not isinstance(q, bool) and 1 <= q <= 100 for q in qs)
        or not isinstance(draws, int) or isinstance(draws, bool) or draws < 1
        or not isinstance(seed, int) or isinstance(seed, bool)
    ):
        raise _config_error("The plan attention.deletion needs q_percent (integers 1..100), random_draws (>= 1) and an integer seed.")
    if deletion.get("score") != _DELETION_SCORE:
        raise _config_error(f"The plan attention.deletion.score must be '{_DELETION_SCORE}' (the raw softmax probability).")
    for key in ("fold", "seed"):
        if not isinstance(stability.get(key), bool):
            raise _config_error(f"The plan attention.stability.{key} must be a boolean.")
    if not isinstance(attention.get("channel_gate_summary"), bool):
        raise _config_error("The plan attention.channel_gate_summary must be a boolean.")
    bootstrap = plan["metrics"]["bootstrap"]
    return AttentionSettings(
        variants=tuple(str(v) for v in variants), levels=dict(levels), flag_abs_rho=float(flag_abs_rho),
        flag_stage=str(levels[flag_level]), qs=tuple(qs), n_random=int(draws), deletion_seed=int(seed),
        topk_fraction=float(fraction), fold=stability["fold"], seed=stability["seed"],
        channel_gate=attention["channel_gate_summary"], boot_B=int(bootstrap["B"]), boot_seed=int(bootstrap["seed"]),
    )


def _frozen_by_variant(members: Sequence[Member], variants: Sequence[str]) -> dict[str, Member]:
    """``{variant: frozen member}`` of the plan's attention variants (D-22); an absent member exits 3."""
    by_id = {m.member_id: m for m in members}
    found: dict[str, Member] = {}
    for variant in variants:
        member = by_id.get(f"frozen:{variant}")
        if member is None:
            raise _mismatch(f"The plan attention variant '{variant}' is not a frozen member of the access set.")
        found[variant] = member
    return found


def _h5_group(handle: h5py.File, member_id: str, slide_id: str) -> h5py.Group:
    """``/<member_key>/<slide_id>`` of ``test/attention.h5``; an absent group exits 3 (the run outputs are incomplete)."""
    try:
        return handle[member_key(member_id)][slide_id]
    except KeyError:
        raise _mismatch(f"test/attention.h5 has no attention of {member_id} for a test slide.") from None


def _h5_attention(handle: h5py.File, member_id: str, slide_id: str) -> np.ndarray:
    return np.asarray(_h5_group(handle, member_id, slide_id)["attention"][...], dtype=np.float64)


def _read_predicted_classes(path: Path, class_names: Sequence[str], member_ids: Sequence[str]) -> dict[tuple[str, str], int]:
    """``{(member_id, slide_id): predicted class index}`` of the given members from ``test/predictions.jsonl`` (D-24: the
    originally predicted class). The file was hash-checked against the run record; a row naming another class exits 3."""
    wanted = set(member_ids)
    found: dict[tuple[str, str], int] = {}
    names = list(class_names)
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        if row.get("member_id") not in wanted:
            continue
        if row.get("predicted_label") not in names:
            raise _mismatch("test/predictions.jsonl holds a predicted label that is not a class of the task.")
        found[(str(row["member_id"]), str(row["slide_id"]))] = names.index(row["predicted_label"])
    return found


def _attention_variant(
    member: Member, recipes: Sequence[dict[str, Any]], settings: AttentionSettings, inputs: HeldoutInputs, handle: h5py.File,
    slide_ids: Sequence[str], patient_keys: Mapping[str, str], predicted: Mapping[tuple[str, str], int],
    device: ResolvedDevice | str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """The randomisation (D-23) and deletion (D-24) checks of one variant: ``(randomisation block, deletion block)``.

    The model is loaded once; each frozen recipe is randomised once; each test bag is loaded once. Per slide: the Spearman rho
    and the top-fraction Jaccard between the trained attention of ``test/attention.h5`` and each randomised copy, and the
    deletion probe of the trained attention against random removal (the originally predicted class's raw softmax
    probability). Both are summarised by the Phase 10 library with patient-cluster CIs; the ``insensitive_to_parameters``
    flag is a flag, not a gate, and nothing here is hidden when it fails.
    """
    name = _device_name(device)
    chunk = int(inputs.plan["inference"].get("instance_chunk_size", 16384))
    contract, model = load_checkpoint(member.checkpoint_dir, device=name, allow_synthetic=inputs.allow_synthetic_fixture)
    try:
        bags = {
            bag.slide_id: bag
            for bag in resolve_member_bags(
                contract, list(slide_ids), processed_dir=processed_dir(), dataset=inputs.dataset, extractions=inputs.extraction_pins
            )
        }
    except BagResolutionError as exc:
        raise _fail(EXIT_MISSING_FEATURES, exc.reason_code, f"{member.member_id}: {exc.message}") from None
    clones = [(recipe, randomize_cascade(model, recipe["stage"], int(recipe["seed"]))) for recipe in recipes]
    rows: list[dict[str, Any]] = []
    groups: list[str] = []
    records = []
    per_slide: list[dict[str, Any]] = []
    for slide_id in slide_ids:
        trained = _h5_attention(handle, member.member_id, slide_id)
        bag = torch.from_numpy(np.ascontiguousarray(batch_predict._load_bag(bags[slide_id]), dtype=np.float32)).to(name)
        if trained.shape != (int(bag.shape[0]),):
            raise _fail(
                EXIT_MISSING_FEATURES, "misaligned_features",
                f"{member.member_id}: the stored attention does not match the bag of a test slide.",
            )
        for recipe, clone in clones:
            randomised = attention_for_bag(clone, bag, chunk)
            rho, reason = attention_lib.spearman(trained, randomised)
            jaccard, _ = attention_lib.topk_jaccard(trained, randomised, settings.topk_fraction)
            rows.append({
                "patient_key": patient_keys[slide_id], "slide_id": slide_id, "stage": recipe["stage"],
                "seed": int(recipe["seed"]), "rho": rho, "jaccard": jaccard, "reason": reason,
            })
            groups.append(patient_keys[slide_id])
        target = predicted.get((member.member_id, slide_id))
        if target is None:
            raise _mismatch(f"test/predictions.jsonl has no prediction of {member.member_id} for a test slide.")
        record = deletion_probe(
            model, bag, trained, target, settings.qs, settings.n_random, settings.deletion_seed, chunk=chunk
        )
        records.append(record)
        per_slide.append({
            "patient_key": patient_keys[slide_id], "base_prob": record.base_prob, "n_patches": record.n_patches,
            "drop_top": list(record.drop_top), "drop_random": list(record.drop_random),
            "flip_top": list(record.flip_top or ()), "flip_random_rate": list(record.flip_random_rate or ()),
        })
    randomisation = attention_lib.summarize_randomization_seeded(
        rows, groups=groups, B=settings.boot_B, seed=settings.boot_seed, flag_abs_rho=settings.flag_abs_rho,
        flag_stage=settings.flag_stage,
    )
    deletion = attention_lib.summarize_deletion(
        records, settings.qs, groups=[patient_keys[sid] for sid in slide_ids], B=settings.boot_B, seed=settings.boot_seed
    )  # IN-03: the CI bootstrap uses the protocol seed; settings.deletion_seed stays the RNG seed of deletion_probe (D-24)
    return (
        {"member_id": member.member_id, "recipes": [r["recipe_id"] for r in recipes], "n_recipes": len(recipes), **randomisation},
        {"member_id": member.member_id, "n_slides": len(records), **deletion, "per_slide": per_slide},
    )


def _merge_pairs(parts: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """The pairs of several ``stability`` results of one slide as one ``stability``-shaped record (median over defined rho)."""
    pairs = [pair for part in parts for pair in part["pairs"]]
    defined = [p["rho"] for p in pairs if p["rho"] is not None]
    return {"pairs": pairs, "median_rho": float(np.median(defined)) if defined else None}


def _stability_block(
    per_slide: Sequence[dict[str, Any]], keys: Sequence[str], settings: AttentionSettings, extra: Mapping[str, Any]
) -> dict[str, Any]:
    summary = attention_lib.summarize_stability_ci(
        [{"patient_key": key, "stability": stability} for key, stability in zip(keys, per_slide, strict=True)],
        groups=list(keys), B=settings.boot_B, seed=settings.boot_seed,
    )
    return {**extra, "pairs_per_slide": len(per_slide[0]["pairs"]) if per_slide else 0, **summary}


def _attention_stability(
    plan: dict[str, Any], document: dict[str, Any], settings: AttentionSettings, handle: h5py.File, slide_ids: Sequence[str],
    patient_keys: Mapping[str, str],
) -> dict[str, Any]:
    """Fold and seed stability from the stored attention alone (D-25): Spearman rho and the top-fraction Jaccard per slide
    over (a) the fold pairs within each repeat, (b) the frozen-vs-fold pairs and (c) the seed pairs, each with patient-cluster
    CIs. Pairs are sorted by member id. Seed stability is null with the D-08 reason when the run has no seed member."""
    frac = settings.topk_fraction
    keys = [patient_keys[sid] for sid in slide_ids]
    folds: dict[str, dict[int, list[tuple[int, str]]]] = {}
    seeds_by_variant: dict[str, list[str]] = {}
    for entry in document["members"]:
        if entry["role"] == "fold":
            match = _FOLD_MEMBER.fullmatch(entry["member_id"])
            if match is None:
                raise _mismatch("A fold member id of the access set is not fold:<variant>:r<repeat>f<fold>.")
            folds.setdefault(match["variant"], {}).setdefault(int(match["repeat"]), []).append((int(match["fold"]), entry["member_id"]))
        elif entry["role"] == "seed":
            seeds_by_variant.setdefault(entry["variant_id"], []).append(entry["member_id"])

    def attention_of(member_ids: Sequence[str], slide_id: str) -> dict[str, np.ndarray]:
        return {mid: _h5_attention(handle, mid, slide_id) for mid in member_ids}

    fold_block: dict[str, Any] | None = None
    fold_reason: str | None = None
    if not settings.fold:
        fold_reason = "fold stability disabled by the plan"
    else:
        fold_block = {}
        for variant in settings.variants:
            repeats = {r: [mid for _k, mid in sorted(items)] for r, items in sorted(folds.get(variant, {}).items())}
            if not repeats:
                continue
            frozen_id = f"frozen:{variant}"
            fold_ids = sorted(mid for ids in repeats.values() for mid in ids)
            within_rows, versus_rows = [], []
            for slide_id in slide_ids:
                att = attention_of([frozen_id, *fold_ids], slide_id)
                within_rows.append(_merge_pairs([
                    attention_lib.stability({mid: att[mid] for mid in ids}, jaccard_fraction=frac) for ids in repeats.values()
                ]))
                versus_rows.append(_merge_pairs([
                    attention_lib.stability({frozen_id: att[frozen_id], mid: att[mid]}, jaccard_fraction=frac) for mid in fold_ids
                ]))
            fold_block[variant] = {
                "frozen_member_id": frozen_id, "n_repeats": len(repeats), "n_fold_models": len(fold_ids),
                "within_repeat": _stability_block(within_rows, keys, settings, {"n_models": len(fold_ids)}),
                "frozen_vs_fold": _stability_block(versus_rows, keys, settings, {"n_models": len(fold_ids) + 1}),
            }
    seed_block: dict[str, Any] | None = None
    seed_reason: str | None = None
    cfg = seed_refit_plan(plan)
    seed_ids = sorted(seeds_by_variant.get(cfg.variant, []))
    if not settings.seed:
        seed_reason = "seed stability disabled by the plan"
    elif not seed_ids:
        seed_reason = SEED_SKIP_MESSAGE
    else:
        members = sorted([f"frozen:{cfg.variant}", *seed_ids])
        rows = [
            attention_lib.stability(attention_of(members, slide_id), jaccard_fraction=frac) for slide_id in slide_ids
        ]
        seed_block = _stability_block(rows, keys, settings, {"variant": cfg.variant, "members": members})
    return {
        "topk_fraction": frac, "fold": fold_block, "fold_reason": fold_reason, "seed": seed_block, "seed_reason": seed_reason,
    }


def _branch_roles(contract: Any) -> list | None:
    """The ``branch_roles`` list of a model contract, ``None`` when the contract has no ``model_config`` or no such list (IN-04)."""
    roles = (contract.model_config or {}).get("branch_roles")
    return roles if isinstance(roles, list) else None


def _attention_channel_gate(
    settings: AttentionSettings, members: Sequence[Member], handle: h5py.File, slide_ids: Sequence[str],
    patient_keys: Mapping[str, str],
) -> dict[str, Any] | None:
    """The channel-gate summary of every attention variant that stores a gate (V4 only; D-26): per slide the mean gate per
    branch and its attention-weighted mean, averaged over the slides. A description of the learned gate, not an importance."""
    if not settings.channel_gate:
        return None
    by_id = {m.member_id: m for m in members}
    by_variant: dict[str, Any] = {}
    for variant in settings.variants:
        member_id = f"frozen:{variant}"
        if "channel_gate_mean" not in _h5_group(handle, member_id, slide_ids[0]):
            continue
        per_slide: list[dict[str, Any]] = []
        for slide_id in slide_ids:
            group = _h5_group(handle, member_id, slide_id)
            if "channel_gate_mean" not in group:
                raise _mismatch(f"test/attention.h5 has no channel gate of {member_id} for a test slide.")
            summary, reason = attention_lib.channel_gate_summary(
                np.asarray(group["channel_gate_mean"][...], dtype=np.float64), _h5_attention(handle, member_id, slide_id)
            )
            per_slide.append({
                "patient_key": patient_keys[slide_id], "reason": reason,
                "mean_gate": summary["mean_gate"] if summary else None,
                "attention_weighted_gate": summary["attention_weighted_gate"] if summary else None,
            })
        defined = [s for s in per_slide if s["mean_gate"] is not None]
        roles = _branch_roles(read_contract(by_id[member_id].checkpoint_dir))
        n_branches = len(defined[0]["mean_gate"]) if defined else 0
        by_variant[variant] = {
            "member_id": member_id, "n_slides": len(per_slide), "n_slides_undefined": len(per_slide) - len(defined),
            "n_branches": n_branches, "branches": list(roles) if isinstance(roles, list) and len(roles) == n_branches else None,
            "mean_gate": [float(v) for v in np.mean([s["mean_gate"] for s in defined], axis=0)] if defined else None,
            "attention_weighted_gate": (
                [float(v) for v in np.mean([s["attention_weighted_gate"] for s in defined], axis=0)] if defined else None
            ),
            "per_slide": per_slide,
        }
    return {"label": attention_lib.CHANNEL_GATE_LABEL, "by_variant": by_variant}


def compute_attention_checks(
    stage: _StageRun, document: dict[str, Any], members: Sequence[Member], settings: AttentionSettings, handle: h5py.File,
    predicted: Mapping[tuple[str, str], int], device: ResolvedDevice | str,
) -> dict[str, Any]:
    """Every attention quantity of the run from the members' test bags and ``test/attention.h5`` (D-22..D-26).

    The recipes are read from the access set's ``derived`` list, never from the plan, so a stage or a seed cannot be added
    after the freeze (D-23, T-16-70). Returns the sections of ``attention_checks.json`` that hold numbers: ``randomisation``,
    ``deletion``, ``stability`` and ``channel_gate_summary``.
    """
    inputs = stage.inputs
    by_id = inputs.dataset.by_slide_id()
    slide_ids = sorted(inputs.test_ids)
    patient_keys = {sid: inputs.dataset.patient_key(by_id[sid]) for sid in slide_ids}
    by_variant = _frozen_by_variant(members, settings.variants)
    randomisation: dict[str, Any] = {}
    deletion: dict[str, Any] = {}
    for variant, member in by_variant.items():
        recipes = [r for r in document["derived"] if r["parent_member_id"] == member.member_id]
        if not recipes:
            raise _mismatch(f"The frozen access set has no randomisation recipe for {member.member_id}.")
        randomisation[variant], deletion[variant] = _attention_variant(
            member, recipes, settings, inputs, handle, slide_ids, patient_keys, predicted, device
        )
    return {
        "randomisation": {"levels": dict(settings.levels), "by_variant": randomisation},
        "deletion": {
            "q_percent": list(settings.qs), "n_random": settings.n_random, "seed": settings.deletion_seed,
            "bootstrap_seed": settings.boot_seed, "score": _DELETION_SCORE, "wording": ATTENTION_DELETION_WORDING, "by_variant": deletion,
        },
        "stability": _attention_stability(stage.plan, document, settings, handle, slide_ids, patient_keys),
        "channel_gate_summary": _attention_channel_gate(settings, members, handle, slide_ids, patient_keys),
    }


def _attention_payload(
    stage: _StageRun, access: Mapping[str, Any], settings: AttentionSettings, sections: Mapping[str, Any]
) -> dict[str, Any]:
    """``attention_checks.json`` (``heldout-attention-checks/1.0``; D-26, D-28): the D-28 header, the sections, the RNG note and
    the caveats LAST. Nothing here describes a result as an explanation or a localisation."""
    inputs = stage.inputs
    by_id = inputs.dataset.by_slide_id()
    samples = [by_id[sid] for sid in inputs.test_ids]
    n_patients = len({inputs.dataset.patient_key(s) for s in samples})
    n_institutions = len({s.site_id for s in samples})
    count = int(access["test_access_count"])
    return {
        "schema": ATTENTION_CHECKS_SCHEMA,
        "run_id": access["run_id"], "test_access_count": count, "rerun_count": int(access["rerun_count"]),
        "subject_sha256": access["subject_sha256"], "honesty_level": access["honesty_level"],
        "label": run_label(str(access["honesty_level"]), n_patients, n_institutions, count),
        "variants": list(settings.variants), "deployed_member_id": DEPLOYED_MEMBER_ID,
        "n_slides": len(samples), "n_patients": n_patients,
        **sections,
        "rng_scheme": ATTENTION_RNG_SCHEME,
        "caveats": list(ATTENTION_CAVEATS),
    }


def _check_attention_modes(args: argparse.Namespace) -> None:
    """The flag combinations of ``--stage attention`` (exit 2; nothing is read yet): ``--rerun`` and ``--reason`` go together."""
    if args.rerun and args.reason is None:
        raise _config_error("--rerun needs --reason TEXT (at least 10 non-space characters).")
    if args.reason is not None and not args.rerun:
        raise _config_error("--reason belongs to --rerun; the first attention stage needs no reason.")


def _check_unlocked_outputs(stage: _StageRun) -> Path:
    """The run's own unlock outputs must exist and match the hashes the run stage recorded; returns ``test/attention.h5``.

    A run directory whose run stage did not complete (no ``run`` record in the manifest, a missing file) has no unlock of its
    own: exit 4 ``attention_before_unlock``. A file that differs from its recorded hash exits 3 ``frozen_set_mismatch``.
    """
    test_dir = stage.run_dir / TEST_DIR
    record = stage.manifest.get("run")
    outputs = record.get("outputs") if isinstance(record, dict) else None
    needed = (METRICS_FILE, ATTENTION_FILE, PREDICTIONS_FILE)
    if not isinstance(outputs, dict) or not all((test_dir / name).is_file() for name in needed):
        raise _fail(
            EXIT_TEST_REFUSED, "attention_before_unlock",
            "This run directory has no completed run stage; the attention stage needs the unlock outputs of its own run.",
            access_count=stage.lock["access_count"],
        )
    for name in (ATTENTION_FILE, PREDICTIONS_FILE):
        if outputs.get(name) != _file_sha256(test_dir / name):
            raise _mismatch(f"test/{name} differs from the hash the run stage recorded.")
    return test_dir / ATTENTION_FILE


def run_attention_stage(args: argparse.Namespace, session: dict[str, Any] | None = None) -> int:
    """``--stage attention``: the attention checks on the test bags under the EXISTING evaluation grant (D-22..D-26, D-39).

    Held-out attention exists only here (XR-15, R-49): the Phase 10 library runs in this process; ``experiments/
    attention_checks.py`` is never imported or spawned. Order: the frozen access set is read from disk and, read only, the
    lock must already hold an access with ITS subject (else exit 4 ``attention_before_unlock``; Phase 5 would grant a first
    access to a SYNTHETIC-TESTED subject without confirmation, so this check comes before any ``acquire``) -> the freeze
    record and this run's unlock outputs -> existing outputs (exit 2 ``outputs_exist_without_rerun``, or
    ``--rerun --reason`` into ``test/rerun_<n>/``) -> live members equal to the frozen ones -> every bag -> the device ->
    ``acquire`` with ``new_access=False`` and ``confirm_first_access=False`` (the same subject: ``is_new`` false, one more
    evaluation, count unchanged) -> ``test/attention_access.json`` through the one writer -> the checks ->
    ``attention_checks.json`` (scanned before it is published) -> the manifest.
    """
    started = time.monotonic()
    session = session if session is not None else {}
    _check_attention_modes(args)
    stage = _open_stage(args, "attention", session, allow_spent=True)
    try:
        return _attention(args, stage, session, started)
    except CliError as exc:
        _record_stage_failure(stage.run_dir, exc, "attention")
        raise


def _attention(args: argparse.Namespace, stage: _StageRun, session: dict[str, Any], started: float) -> int:
    inputs, plan, run_dir = stage.inputs, stage.plan, stage.run_dir
    _check_honesty(stage)
    document = _read_access_set(stage, verify_freeze=False)
    subject = access_subject(document)
    subject_sha = subject_sha256(subject)
    lock = TestLock.from_cv_split_dict(inputs.split_mapping)
    recorded = [a for a in lock.accesses() if a.get("subject_sha256") == subject_sha]
    if not recorded:  # read only, before any acquire: the first access is never made by this stage (D-39, T-16-68)
        raise _fail(
            EXIT_TEST_REFUSED, "attention_before_unlock",
            "The lock holds no access of this run's frozen subject; held-out attention needs the unlock first "
            "(--stage run), and this stage never makes an access.",
            access_count=lock.access_count(),
        )
    _check_freeze_record(stage, document)
    _check_unlocked_outputs(stage)
    settings = attention_settings(plan)

    checks_file = run_dir / TEST_DIR / ATTENTION_CHECKS_FILE
    rerun_entry: dict[str, Any] | None = None
    target_rel = TEST_DIR
    if args.rerun:
        if not checks_file.is_file():
            raise _config_error("--rerun needs the attention outputs of this run directory; run --stage attention first.")
        reason = _check_reason(args.reason)
        done = _completed_reruns(run_dir)
        if done != list(range(1, len(done) + 1)):
            raise _config_error("The test/rerun_<n>/ directories of this run are not numbered 1, 2, ... in order.")
        n = len(done) + 1
        target_rel = f"{TEST_DIR}/rerun_{n}"
        leftovers = [
            p.name for p in (run_dir / target_rel).iterdir() if p.name not in (RUN_TMP_DIR, ATTENTION_ACCESS_FILE)
        ] if (run_dir / target_rel).is_dir() else []
        if leftovers:
            raise _config_error(f"{target_rel}/ holds an unfinished run rerun; finish it with --stage run --rerun first.")
        code_commit, files_changed = _code_changes(recorded[0].get("git_commit"))
        rerun_entry = {
            "n": n, "stage": "attention", "reason": reason, "code_commit": code_commit, "files_changed": files_changed,
            "created_at": _now_iso(),
        }
    elif checks_file.exists():
        raise _fail(
            EXIT_CONFIG, "outputs_exist_without_rerun",
            "test/attention_checks.json already exists; it is never overwritten "
            "(a code-only fix is recomputed with --rerun --reason).",
        )

    members = _frozen_members(stage, document)
    by_variant = _frozen_by_variant(members, settings.variants)
    _check_bags(list(by_variant.values()), inputs)
    predicted = _read_predicted_classes(
        run_dir / TEST_DIR / PREDICTIONS_FILE, inputs.task.class_names, [m.member_id for m in by_variant.values()]
    )
    device = args.device or plan["inference"]["device"]

    with _inference_device(device, run_id=run_dir.name, lease_timeout=args.lease_timeout, purpose=ATTENTION_PURPOSE) as resolved:
        grant = _acquire_access(inputs, subject, run_dir.name, confirm=False, session=session)
        session["count"] = grant.test_access_count
        if grant.is_new:  # impossible after the recorded-access check; an attention stage never makes an access
            raise _fail(
                EXIT_TEST_REFUSED, "attention_before_unlock", "The attention stage created a new access; this must never happen.",
                access_count=grant.test_access_count,
            )
        prior = load_run_manifest(run_dir)
        spent = {**(prior.get("test_access") or {}), "test_access_count": grant.test_access_count}
        reruns = list(prior.get("reruns") or [])
        if rerun_entry is not None:
            reruns = [r for r in reruns if not (r.get("n") == rerun_entry["n"] and r.get("stage") == "attention")] + [rerun_entry]
        lease = prior.get("gpu_lease") if (prior.get("gpu_lease") or {}).get("mode") == "on" else None
        if lease is None:
            lease = {"mode": "not_required"} if _device_name(resolved) == "cpu" else {"mode": "on", "purpose": ATTENTION_PURPOSE}
        # the ledger follows the lock at once (a rerun is disclosed when it is evaluated), then the record of the access
        _write_stage_manifest(
            run_dir, inputs, stage="attention", status="running", test_access=spent, gpu_lease=lease,
            extra={"reruns": reruns, "lock_file_sha256_after": grant.lock_file_sha256_after},
        )
        record_rel = f"{target_rel}/{ATTENTION_ACCESS_FILE}"
        write_test_access_record(run_dir, grant, relpath=record_rel)
        with h5py.File(run_dir / TEST_DIR / ATTENTION_FILE, "r") as handle:
            sections = compute_attention_checks(stage, document, members, settings, handle, predicted, resolved)
        device_used = _device_name(resolved)

    access = {
        "run_id": run_dir.name, "test_access_count": grant.test_access_count,
        "rerun_count": rerun_entry["n"] if rerun_entry else 0, "subject_sha256": grant.subject_sha256,
        "honesty_level": inputs.honesty_level,
    }
    payload = _attention_payload(stage, access, settings, sections)
    _identifier_check(payload, "attention_checks.json")
    published = publish_outputs(run_dir, {ATTENTION_CHECKS_FILE: payload}, target_rel=target_rel)
    report = scan_run_dir(run_dir, check_test_ids=False)
    if report["identifier_hits"]:
        raise _fail(
            EXIT_INTEGRITY, "sanitisation_failed",
            f"{len(report['identifier_hits'])} identifier finding(s) in the run directory after the attention stage.",
        )
    seconds = round(time.monotonic() - started, 3)
    file_sha = _sha256_bytes((run_dir / target_rel / ATTENTION_CHECKS_FILE).read_bytes())
    extra: dict[str, Any] = {
        "reruns": reruns, "lock_file_sha256_after": grant.lock_file_sha256_after,
        "stage_seconds": {f"attention_rerun_{rerun_entry['n']}" if rerun_entry else "attention": seconds},
    }
    if rerun_entry is None:  # the access record of the attention stage itself; a rerun is disclosed in reruns[] only
        extra["attention"] = {
            "file": f"{TEST_DIR}/{ATTENTION_CHECKS_FILE}", "sha256": file_sha, "access_record": record_rel,
            "is_new": grant.is_new, "access_index": grant.access_index, "variants": list(settings.variants),
            "n_recipes": len(document["derived"]), "device": device_used,
            "scan": {"files_scanned": report["files_scanned"], "clean": report["clean"]},
        }
    _write_stage_manifest(
        run_dir, inputs, stage="attention", status="completed", test_access=spent, gpu_lease=lease, extra=extra,
    )
    print(json.dumps({
        "run_id": run_dir.name,
        "run_dir": relative_to_repo(run_dir),
        "stage": "attention",
        "status": "pass",
        **({"rerun": rerun_entry["n"], "code_commit": rerun_entry["code_commit"], "files_changed": rerun_entry["files_changed"]}
           if rerun_entry else {}),
        "honesty_level": inputs.honesty_level,
        "subject_sha256": subject_sha,
        "is_new": grant.is_new,
        "access_index": grant.access_index,
        "test_access_count": grant.test_access_count,
        "rerun_count": access["rerun_count"],
        "variants": list(settings.variants),
        "n_recipes": len(document["derived"]),
        "outputs": published,
        "output_dir": target_rel,
        "device": device_used,
        "scan": {"files_scanned": report["files_scanned"], "clean": report["clean"]},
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
    ap.add_argument("--confirm-unlock", action="store_true", help=f"the first real unlock ({_stages_taking('confirm_unlock')})")
    ap.add_argument(
        "--new-test-access", action="store_true",
        help="a different frozen set against a lock that already holds an access, prepared and run in a new run dir "
        f"({_stages_taking('new_test_access')})",
    )
    ap.add_argument(
        "--reason", default=None,
        help=f"reason text of --new-test-access or --rerun, at least 10 non-space characters ({_stages_taking('reason')})",
    )
    ap.add_argument(
        "--rerun", action="store_true",
        help=f"recompute a code-only fix into test/rerun_<n>/ under the same access ({_stages_taking('rerun')})",
    )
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
    if args.stage == "run":
        return run_run_stage(args, session)
    if args.stage == "attention":
        return run_attention_stage(args, session)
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
