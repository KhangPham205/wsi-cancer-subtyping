"""The held-out test evaluation CLI of Phase 16 (EVV-01; D-03, D-07, D-09, D-10, D-27, D-29, D-38, D-40).

One command runs the single unlock of the held-out test as separate stages (D-09)::

    preflight -> seed-refits -> freeze -> run (unlock) -> attention

This module currently holds the CLI contract, the committed-plan loader, the held-out input loader and the first half
of the ``preflight`` stage (16-11); the later stages extend :data:`STAGES`, :data:`STAGE_FLAGS` and the ``--stage``
choices of :func:`build_parser`.

Run::

    python experiments/evaluate_test.py --config experiments/configs/heldout_eval.yaml --stage preflight

``--config`` is the frozen evaluation plan (``kind: vision_heldout``, D-10). A relative ``--config`` resolves against
:func:`wsi_ai.runtime.paths.repo_root`, never the working directory. ``--run-dir`` is a run id or a direct child of the
experiments runs directory (anything else exits 2 ``run_dir_outside_runs``); ``preflight`` without it creates
``<YYYYMMDD-HHMM>_heldout_<plan-sha8>``. ``--allow-synthetic-fixture`` is for tests only: it forces ``SYNTHETIC-TESTED`` and
refuses to run (exit 2) unless the resolved lock directory and runs directory lie outside the source checkout's ``data/``
and ``experiments/runs/``. It never skips the plan git check.

The preflight is READ-ONLY with respect to the held-out test (D-07, RESEARCH Pattern 2): it reads the lock only through
``TestLock.access_count()``, never calls ``acquire``, never creates the lock file and never reads a test feature, a
label-derived prediction or a result. It checks, in this order: the plan is tracked and clean in git, the plan agrees with
the frozen protocol, the split provenance, the test identity (set sha, label CSV, sites, one slide per patient), the frozen
set, the lock state and the real-data gates of D-38. Every result goes to ``preflight.json``.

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
import hashlib
import json
import os
import sys
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import cv_common
import yaml
from cv_common import EXIT_CONFIG, EXIT_INTEGRITY, EXIT_OK, CliError
from wsi_ai.datasets.cohort_batch import is_real_cohort
from wsi_ai.evaluation.run_manifest import (
    RunManifestError,
    load_run_manifest,
    make_run_id,
    update_run_manifest,
    write_run_manifest,
)
from wsi_ai.evaluation.test_lock import TestLock, access_count_line
from wsi_ai.runtime.paths import (
    PathConfigError,
    RunDirError,
    assert_no_absolute_paths,
    eval_locks_dir,
    experiments_runs_dir,
    raw_data_dir,
    relative_to_repo,
    resolve_run_dir,
    resolved_paths_summary,
)
from wsi_ai.tasks.cv_freeze import FrozenSplitIntegrityError, extraction_pins
from wsi_ai.tasks.labels import LabeledDataset, LabelValidationError, load_labeled_dataset
from wsi_ai.tasks.splits import CrossValidationSplit, CVSplitError, load_cv_split
from wsi_ai.tasks.task_config import TaskConfig, TaskConfigError, load_task_config

RUN_KIND = "heldout"
PLAN_KIND = "vision_heldout"
PLAN_VERSION = 1
#: 16-15 adds ``seed-refits`` and ``freeze``, 16-17 ``run`` and 16-21 ``attention``; each extends this tuple, STAGE_FLAGS
#: and the ``--stage`` choices of :func:`build_parser`.
STAGES = ("preflight",)
PREFLIGHT_SCHEMA = "heldout-preflight/1.0"
PREFLIGHT_FILE = "preflight.json"
PREFLIGHT_LABEL = "preflight check; no held-out result exists yet"
DEFAULT_LEASE_TIMEOUT_S = 600.0
DEVICES = ("cpu", "cuda")
GATE_NAMES = ("frozen_set", "registrations_v1_v5", "deployed_v4", "split_and_v0")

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




# --------------------------------------------------------------------------- checks that read the plan's files


def _read_frozen_raw(path: Path) -> dict[str, Any] | None:
    """The parsed frozen set for cross-checks; ``None`` when missing or unparseable (the frozen-set check reports it)."""
    try:
        document = _read_json_file(path)
    except (OSError, ValueError):
        return None
    return document if isinstance(document, dict) else None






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
    ``load_cv_split``, the registry the ablation run recorded, the protocol and the frozen set.
    ``items`` collects one ``{name, status, detail}`` row per passed step for ``preflight.json``.
    """
    plan_path = Path(plan_path)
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

    split_path = plan_ref(plan_path, plan["cv_split"])
    try:
        split = load_cv_split(split_path, dataset)
        split_mapping = _read_json_file(split_path)
    except (CVSplitError, OSError, ValueError) as exc:
        raise _fail(EXIT_INTEGRITY, "split_sha_mismatch", f"The frozen split cannot be loaded: {exc}") from None
    split_sha = _sha256_bytes(split_path.read_bytes())
    test_ids = sorted(split.test)
    _record(items, "test_identity", {"n_test_slides": len(test_ids), "test_set_sha256_12": _short(split.test_set_sha256)})

    ablation_run_dir = resolve_run_dir(plan["ablation_run_id"], must_exist=False)
    frozen_path = ablation_run_dir / "refit" / "frozen_set.json"
    protocol_path = plan_ref(plan_path, plan["eval_protocol"])
    protocol_bytes = protocol_path.read_bytes()
    try:
        protocol = cv_common.load_frozen_protocol(protocol_path)
    except CliError as exc:
        raise _config_error(str(exc)) from None
    frozen = _read_frozen_raw(frozen_path)
    if frozen is None:
        raise _config_error("The ablation run has no readable refit/frozen_set.json.")
    frozen_sha = _sha256_bytes(frozen_path.read_bytes())
    _record(items, "frozen_set", {"sha256_12": _short(frozen_sha), "n_variants": len(frozen.get("variants") or {})})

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
        allow_synthetic_fixture=allow_synthetic_fixture, split_path=split_path, split_sha256=split_sha,
        split=split, split_mapping=split_mapping, registry_path=registry_path, registry_sha256=registry_sha,
        registry=registry, extraction_pins=dict(pins),
        dev_ids=sorted(sid for sid in by_id if sid not in test_set), test_ids=test_ids,
        test_patient_keys=sorted({dataset.patient_key(by_id[sid]) for sid in test_ids}),
        protocol_path=protocol_path, protocol_sha256=_sha256_bytes(protocol_bytes), protocol_bytes=protocol_bytes,
        protocol=protocol, ablation_run_dir=ablation_run_dir, frozen_set_path=frozen_path, frozen_set_sha256=frozen_sha,
        frozen_set=frozen, qc_csv_path=_qc_csv_path(plan),
    )


# --------------------------------------------------------------------------- the read-only lock state (D-07)
def read_lock_state(inputs: HeldoutInputs) -> dict[str, Any]:
    """``{task_id, test_set_sha256, lock_file_rel, access_count}`` read from the lock under ``test_set_sha256``, READ ONLY.

    Only ``TestLock.access_count()`` is called (it never creates a file); ``acquire`` is never used by the preflight.
    """
    lock = TestLock.from_cv_split_dict(inputs.split_mapping)
    return {
        "task_id": lock.task_id, "test_set_sha256": lock.test_set_sha256,
        "lock_file_rel": relative_to_repo(lock.path), "access_count": lock.access_count(),
    }


# --------------------------------------------------------------------------- run dir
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
    block = dict(extra or {})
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


def run_preflight_stage(args: argparse.Namespace, session: dict[str, Any] | None = None) -> int:
    """``--stage preflight`` (part 1): the held-out inputs and the read-only lock state; writes the run files.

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
    gates: dict[str, Any] | None = None
    try:
        inputs = load_heldout_inputs(plan, plan_path, allow_synthetic_fixture=args.allow_synthetic_fixture, items=items)
        lock = read_lock_state(inputs)
        session["count"] = lock["access_count"]
        _record(items, "test_lock", {"key": "test_set_sha256", "lock_file_rel": lock["lock_file_rel"],
                                     "access_count": lock["access_count"], "mode": "read_only"})
    except CliError as exc:
        _record_failure(run_dir, exc, items, honesty, plan_sha, device, session.get("count"))
        raise
    _write_preflight(
        run_dir, status="pass", honesty_level=inputs.honesty_level, items=items, gates=gates, plan_sha=plan_sha,
        test_access_count=lock["access_count"], device=device,
    )
    seconds = round(time.monotonic() - started, 3)
    _write_stage_manifest(
        run_dir, inputs, stage="preflight", status="completed",
        test_access={"status": "locked", "test_access_count": lock["access_count"], "test_set_sha256": lock["test_set_sha256"]},
        extra={
            "test_lock": {k: lock[k] for k in ("task_id", "test_set_sha256", "lock_file_rel")},
            "device": device,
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
        "resolved_paths": resolved_paths_summary(
            run_dir=run_dir, plan=plan_path, cv_split=inputs.split_path, frozen_set=inputs.frozen_set_path,
            eval_locks=eval_locks_dir(), experiments_runs=experiments_runs_dir(),
        ),
    }, indent=2))
    return EXIT_OK


def _record_failure(
    run_dir: Path, exc: CliError, items: list[dict[str, Any]], honesty: str, plan_sha: str, device: str, count: int | None
) -> None:
    """Write the failing item and ``status: fail`` into ``preflight.json`` and, when a manifest exists, its last failure."""
    payload = exc.stderr_payload()
    failure = {"reason": payload.get("reason"), "exit_code": exc.code, "message": str(exc)}
    items.append({"name": f"failed:{payload.get('reason')}", "status": "fail", "detail": str(exc)})
    _write_preflight(
        run_dir, status="fail", honesty_level=honesty, items=items, gates=None, plan_sha=plan_sha,
        test_access_count=count, device=device, failure=failure,
    )
    if (run_dir / "run_manifest.json").exists():
        update_run_manifest(run_dir, last_failure={"reason": failure["reason"], "exit_code": exc.code, "stage": "preflight"})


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
    if args.stage == "preflight":
        return run_preflight_stage(args, session)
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
