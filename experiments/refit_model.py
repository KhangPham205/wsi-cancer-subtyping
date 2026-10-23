"""Refit V0 on the whole development set and save it as a calibrated contract 1.1 (BAS-04; D-28, D-29).

Thin CLI over :func:`refit_from_cv_run` (09-22), the one refit implementation that ``run_ablation.py --stage refit`` also calls
for V1-V5 (it passes the variant's context hook and the invocation's held lease), which wraps
:func:`wsi_ai.training.runner.run_refit`: ONE Phase 5 ``run_training`` call on the frozen refit
split (``split.refit.train``; ``split.refit.inner_val`` is monitored and guarded, it selects nothing) inside ONE
GPU session (lease, Ollama unload, VRAM headroom, then CUDA). The CLI builds no split of its own. It is generic
by config, so Phase 9 reuses it for V1-V5.

Protocol v3 (ADR-38). The refit is the PRE-REGISTERED one: a protocol without the v3 ``cv.refit`` rule is refused
(exit 2, "A refit needs protocol v3"). E is the lower median of the best epochs of THIS variant's CV units
(``cv_common.cv_best_epochs``, ``refit_rule.refit_epochs``); the refit trains exactly E epochs at the constant
shared learning rate with no early stopping and keeps the FINAL weights. The rule, E and the CV run E came from
(``cv_run_id``, ``n_units``, ``statistic``, the sorted best epochs) are recorded in ``contract.training.refit``,
in ``report.json`` (``refit_rule``) and in the run manifest.

The learning rate is the protocol's (asserted equal to the shared-hparams file's and to the CV run's), the
temperature is the pooled out-of-fold one of the CV run's ``calibration/temperature.json`` (an approximation when
applied to the refit model, and labelled so inside the checkpoint). The held-out test set stays locked (07 D-03):
the run reads the test lock only (count must be 0) and finishes by scanning the run directory for test slide ids,
test patient keys, TCGA barcodes and GDC UUIDs. The registered output of this run is the checkpoint Phase 16 will
test (R-29): ``register_model.py`` binds the model card to its ``weights_sha256``.

Run::

    python experiments/refit_model.py --config experiments/configs/tcga_nsclc_v0_cv.yaml --cv-run <cv run id or dir>
    python experiments/refit_model.py --config ... --cv-run ... --run-dir <runs dir>/refit/V0   # Phase 9 style

Run directory ``<experiments runs dir>/<YYYYMMDD-HHMM>_refit_v0_<config-sha8>/`` (or ``--run-dir``, which must lie
inside the experiments runs dir)::

    run_manifest.json (kind refit_v0)  config.yaml  report.json (metrics.test = {status: locked})
    checkpoint/<model_id>/{checkpoint.json, model_weights.pt}

Exit codes (07 D-05): 0 ok, 1 training diverged (nothing is written), 2 usage / config / protocol / preflight /
an incomplete CV run / a run directory outside the runs dir, 3 integrity (learning rate, protocol, split or
held-out set differs from the CV run; refusal to overwrite), 4 test access refused or a test id leaked, 5
``gpu_busy``, 6 missing or non-pinned features, 9 the chance-level guard refused the refit checkpoint as
uninformative. Errors are one JSON object on stderr; stdout is one JSON summary. Neither 5 nor 6 ever falls back
to the CPU.

The chance-level guard (protocol v3, ADR-38) judges the FINAL weights' train and inner-validation metrics with the
thresholds of the pre-registered ``cv.refit.guard`` (``refit_rule.evaluate_refit_guard``). Run manifest status
(CR-01: ``completed`` is the LAST write, after the lock comparison, the guard and the scan): ``completed`` (guard
passed, lock count unchanged, directory clean), ``refused_test_lock`` (lock count changed, exit 4),
``refused_uninformative`` (guard failed, exit 9; the run directory and its checkpoint are kept as evidence and are
not registrable), ``refused_test_ids`` (a dirty scan, exit 4); ``finalizing`` is the transient status while the scan
runs. The verdict is recorded as ``refit_guard`` in ``report.json`` and in the manifest.
"""

from __future__ import annotations

import argparse
import contextlib
import dataclasses
import json
import math
import os
import shutil
import sys
import time
from collections.abc import Callable, Iterator, Mapping
from pathlib import Path
from typing import Any

import cv_common
import yaml
from cv_common import (
    EXIT_CONFIG,
    EXIT_INTEGRITY,
    EXIT_ITEMS_FAILED,
    EXIT_MISSING_FEATURES,
    EXIT_OK,
    EXIT_TEST_REFUSED,
    CliError,
    CompletedCVRun,
    CVInputs,
)
from wsi_ai.evaluation.cv_analysis import TEMPERATURE_TRANSFER_NOTE, scan_run_dir
from wsi_ai.evaluation.refit_rule import evaluate_refit_guard, refit_epochs
from wsi_ai.evaluation.run_manifest import (
    make_run_id,
    update_run_manifest,
    write_run_manifest,
)
from wsi_ai.evaluation.test_lock import TestAccessRefused
from wsi_ai.models.checkpoint import CheckpointError
from wsi_ai.privacy import PrivacyLeakError, assert_public_payload_clean
from wsi_ai.runtime.gpu_lease import GpuBusyError, GpuLeaseConfigError
from wsi_ai.runtime.gpu_session import (
    GPU_BUSY_EXIT_CODE,
    add_gpu_lease_arguments,
    gpu_session,
    validate_lease_mode,
)
from wsi_ai.runtime.paths import (
    PathConfigError,
    assert_run_dir_allowed,
    experiments_runs_dir,
    gpu_lock_path,
    relative_to_repo,
    resolve_run_dir,
    resolved_paths_summary,
)
from wsi_ai.training.bag_dataset import resolve_bags
from wsi_ai.training.runner import (
    FeatureIdentityError,
    MissingFeaturesError,
    TrainingDivergedError,
    run_refit,
)

REFIT_MANIFEST_KIND = "refit_v0"
REFIT_REPORT_SCHEMA = "refit-report/1.0"
DEFAULT_MODEL_VERSION = "1.0.0"
CV_LABEL = "model-selection estimate"
SUMMARY_METRICS = ("roc_auc", "balanced_accuracy", "accuracy", "brier")
_CI_KEYS = ("mean", "sd", "ci95", "ci_method")


# --------------------------------------------------------------------------- helpers
def _finite(value: Any) -> Any:
    """Strict-JSON view: non-finite floats become ``None`` (an undefined value stays undefined)."""
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, Mapping):
        return {str(k): _finite(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_finite(v) for v in value]
    return value


def _write_json_atomic(path: Path, payload: Any) -> None:
    """Registry privacy profile first (no identifier, no path), then one atomic strict-JSON write."""
    safe = _finite(payload)
    try:
        assert_public_payload_clean(safe)
    except PrivacyLeakError as exc:
        message = f"{path.name} would carry an identifier or a path."
        raise CliError(
            EXIT_TEST_REFUSED, message,
            {"error": "identifier_in_output", "file": path.name, "n_findings": len(exc.findings), "message": message},
        ) from None
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".tmp{os.getpid()}")
    try:
        tmp.write_text(json.dumps(safe, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def _log(message: str) -> None:
    print(message, file=sys.stderr, flush=True)


@contextlib.contextmanager
def _runtime_errors() -> Iterator[None]:
    """Map the typed runtime failures of feature resolution, the lease and the refit onto the D-05 exit table."""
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
    except TrainingDivergedError as exc:
        raise CliError(
            EXIT_ITEMS_FAILED, str(exc), {"error": "training_diverged", "stage": exc.stage, "message": str(exc)}
        ) from None
    except FeatureIdentityError:
        raise CliError(EXIT_INTEGRITY, "Selected feature caches mix encoders or patch definitions.") from None
    except GpuLeaseConfigError as exc:
        raise CliError(EXIT_CONFIG, str(exc)) from None
    except CheckpointError as exc:
        raise CliError(EXIT_CONFIG, str(exc)) from None
    except ValueError as exc:
        raise CliError(EXIT_CONFIG, str(exc)) from None


# --------------------------------------------------------------------------- the CV run's facts (D-28, D-29)
#: The config keys that define the recipe a refit repeats (WR-05). ``model_id_prefix``, ``refit_model_id``,
#: ``model_version`` and ``lease`` name or schedule the run and may differ from the CV run's.
RECIPE_KEYS = (
    "run_kind", "variant", "architecture", "provenance", "test_policy", "task_config", "eval_protocol",
    "training_defaults", "shared_hparams", "cohort_extractions", "cv", "features", "missing_features", "model",
    "training", "dual_path",
)


def check_cv_run_config(
    cfg: Mapping[str, Any], cv_run: CompletedCVRun, recipe_cfg: Mapping[str, Any] | None = None
) -> None:
    """The refit config must equal the CV run's byte copy of its config on :data:`RECIPE_KEYS` (exit 3 naming them).

    The CV run directory holds ``config.yaml``, the config the CV run executed. An unreadable copy exits 2.
    ``dual_path`` (09-22) is part of the recipe: a key that is absent on both sides (V0, the legacy configs) is equal.
    ``recipe_cfg`` replaces ``cfg`` in the comparison: Phase 9 passes the canonical bytes of the materialised variant,
    which leave out the run-level ``training.device`` exactly like the CV run's copy does (D-29).
    """
    cfg = cfg if recipe_cfg is None else recipe_cfg
    try:
        recorded = yaml.safe_load((cv_run.run_dir / "config.yaml").read_bytes())
    except (OSError, yaml.YAMLError):
        raise CliError(EXIT_CONFIG, "The CV run's config copy cannot be read.") from None
    if not isinstance(recorded, Mapping):
        raise CliError(EXIT_CONFIG, "The CV run's config copy is not a mapping.")
    different = [key for key in RECIPE_KEYS if cfg.get(key) != recorded.get(key)]
    if different:
        raise CliError(
            EXIT_INTEGRITY, f"The refit config differs from the CV run's config in {', '.join(different)}.",
            {"error": "config_mismatch", "keys": different,
             "message": f"The refit config differs from the CV run's config in {', '.join(different)}."},
        )


def check_cv_run_matches(inputs: CVInputs, cv_run: CompletedCVRun, learning_rate: float) -> str:
    """The refit inputs must be exactly the ones the CV run used (exit 3); returns the pilot run id of the amendment.

    Compared: the split file sha and the held-out set sha, the honesty level and the learning rate across the
    protocol, the shared-hparams file, the CV run's protocol copy and its manifest. The CV run's protocol copy
    must be the current file, or the v2 file that the v3 refit-rule amendment of THIS CV run started from.
    """
    manifest = cv_run.manifest
    recorded = manifest.get("inputs") if isinstance(manifest.get("inputs"), dict) else {}
    split_record = recorded.get("cv_split") if isinstance(recorded.get("cv_split"), dict) else {}
    if split_record.get("sha256") != inputs.split_sha256:
        raise CliError(EXIT_INTEGRITY, "The frozen split differs from the one the CV run used.")
    split_block = manifest.get("split") if isinstance(manifest.get("split"), dict) else {}
    if split_block.get("test_set_sha256") != inputs.split.test_set_sha256:
        raise CliError(EXIT_INTEGRITY, "The held-out set differs from the one the CV run used.")
    if manifest.get("honesty_level") != inputs.honesty_level:
        raise CliError(EXIT_INTEGRITY, "The CV run's honesty level does not match the config and cohort.")
    protocol = cv_common.load_frozen_protocol(inputs.protocol_path)
    if cv_run.protocol_sha256 != inputs.protocol_sha256 and cv_run.protocol_sha256 != _v2_sha_amended_from(
        protocol, cv_run
    ):
        raise CliError(EXIT_INTEGRITY, "The evaluation protocol differs from the CV run's protocol copy.")

    def shared_lr(source: Any) -> Any:
        block = source.get("shared_hparams") if isinstance(source, Mapping) else None
        return block.get("learning_rate") if isinstance(block, Mapping) else None

    try:
        shared_file = yaml.safe_load(inputs.shared_path.read_bytes())
    except (OSError, yaml.YAMLError):
        raise CliError(EXIT_CONFIG, "The shared-hparams file cannot be read.") from None
    values = {
        "the protocol": learning_rate,
        "the shared-hparams file": shared_file.get("learning_rate") if isinstance(shared_file, Mapping) else None,
        "the CV run's protocol copy": shared_lr(cv_run.protocol),
        "the CV run manifest": manifest.get("learning_rate"),
    }
    different = [name for name, value in values.items() if not _same_number(value, learning_rate)]
    if different:
        raise CliError(
            EXIT_INTEGRITY, f"The learning rate of {', '.join(different)} differs from the protocol's.",
            {"error": "learning_rate_mismatch", "sources": different,
             "message": "the learning rate is not the same in the protocol, the shared-hparams file and the CV run"},
        )
    protocol_shared = protocol.get("shared_hparams") or {}
    return str(protocol_shared.get("pilot_run_id"))


def _v2_sha_amended_from(protocol: Mapping[str, Any], cv_run: CompletedCVRun) -> str | None:
    """The v2 file sha the v3 refit-rule amendment of THIS CV run started from, else ``None``.

    The CV run ran under the v2 protocol and the v3 amendment (``run_cv.py --record-refit-rule``) recorded that
    run: its copy is accepted only when the last amendment changed exactly ``cv.refit`` and names this run id.
    """
    amendments = protocol.get("amendments")
    last = amendments[-1] if isinstance(amendments, list) and amendments else None
    if (
        isinstance(last, Mapping)
        and last.get("changed_keys") == ["cv.refit"]
        and last.get("cv_run_id") == cv_run.run_id
    ):
        return last.get("from_sha256")
    return None


def _same_number(value: Any, expected: float) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and float(value) == float(expected)


def build_calibration_block(temperature: Mapping[str, Any], cv_run_id: str) -> dict[str, Any]:
    """The D-29 ``calibration`` block (the 09 D-10 key names) from ``calibration/temperature.json``."""
    after = temperature.get("after_crossfit") if isinstance(temperature.get("after_crossfit"), Mapping) else {}
    bounds = temperature.get("bounds")
    return _finite({
        "method": "temperature",
        "temperature": temperature.get("temperature"),
        "fitted_on": "pooled_oof_logits",
        "n_predictions": temperature.get("n_predictions"),
        "repeats": temperature.get("repeats"),
        "log_t_bounds": list(bounds) if isinstance(bounds, (list, tuple)) else None,
        "at_bound": temperature.get("at_bound"),
        "n_fits_at_bound": after.get("n_fits_at_bound"),
        "per_repeat_t": dict(temperature["per_repeat_t"]) if isinstance(temperature.get("per_repeat_t"), Mapping) else None,
        "source_run_id": cv_run_id,
        "after_crossfit": {key: after.get(key) for key in ("brier", "ece_em5", "nll")},
        "note": TEMPERATURE_TRANSFER_NOTE,
    })


def build_training_cv_block(
    inputs: CVInputs, cv_run: CompletedCVRun, learning_rate: float, pilot_run_id: str
) -> dict[str, Any]:
    """The D-29 ``training.cv`` block of a refit checkpoint (no ``fold`` key: a refit is not a fold model)."""
    metrics = cv_run.summary.get("metrics") if isinstance(cv_run.summary.get("metrics"), Mapping) else {}
    summary = {
        name: {key: (metrics.get(name) or {}).get(key) for key in _CI_KEYS}
        for name in SUMMARY_METRICS
        if isinstance(metrics.get(name), Mapping)
    }
    config = inputs.split.config
    return _finite({
        "cv_run_id": cv_run.run_id,
        "cv_split_sha256": inputs.split_sha256,
        "test_set_sha256": inputs.split.test_set_sha256,
        "eval_protocol_sha256": inputs.protocol_sha256,
        "cv_eval_protocol_sha256": cv_run.protocol_sha256,
        "grouping": config.grouping,
        "n_folds": config.n_folds,
        "n_repeats": config.n_repeats,
        "label": CV_LABEL,
        "summary": summary,
        "lr_selection": {"pilot_run_id": pilot_run_id, "learning_rate": float(learning_rate)},
    })


# --------------------------------------------------------------------------- run
def _open_session(device: str, lease_cfg: tuple[str, float, str | None, float]) -> Any:
    """The ONE GPU session of the invocation (lease, Ollama unload, VRAM headroom); the refit never acquires (D-16)."""
    mode, wait_s, ollama_host, min_free_gib = lease_cfg
    return gpu_session(
        device=device,
        mode=mode,
        holder_kind="cli",
        holder_id=f"refit_model:{os.getpid()}",
        purpose="refit",
        wait_s=wait_s,
        ollama_host=ollama_host,
        min_free_bytes=int(min_free_gib * 1024**3),
    )


def _lease_block(summary: Mapping[str, Any], hold_s: float, *, held: bool = False) -> dict[str, Any]:
    """The manifest's ``gpu_lease`` block; ``held`` = the caller (``run_ablation --stage refit``) owns the session."""
    if not summary["required"]:
        mode = "not_required"
    else:
        mode = "held_by_caller" if held else "per_invocation"
    return {
        "mode": mode,
        "lease_mode": summary["mode"],
        "wait_s": summary["waited_s"],
        "hold_s": round(hold_s, 3),
        "unload": summary["unload"],
        "headroom": summary["headroom"],
    }


def _lock_block(before: Mapping[str, Any], after: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "task_id": before["task_id"],
        "test_set_sha256": before["test_set_sha256"],
        "lock_file_rel": before["lock_file_rel"],
        "access_count_before": before["access_count"],
        "access_count_after": after["access_count"],
    }


def _choose_run_dir(run_dir: Path | None, run_id: str | None, inputs: CVInputs) -> tuple[Path, str]:
    """``(run dir, run id)``: an explicit run dir must lie inside the runs dir (exit 2), an existing one exits 3."""
    run_id = run_id or make_run_id(REFIT_MANIFEST_KIND, inputs.config_sha256)
    if run_dir is not None:
        run_dir = assert_run_dir_allowed(cv_common.resolve_arg_path(run_dir))
    else:
        run_dir = resolve_run_dir(run_id, must_exist=False)
    if run_dir.exists():
        raise CliError(EXIT_INTEGRITY, "The run directory already exists; refusing to overwrite it.")
    return run_dir, run_id


def _preflight_features(ctx: Any, inputs: CVInputs) -> None:
    """Resolve every DEVELOPMENT slide at its pinned extraction before the lease or any training (exit 6)."""
    _, missing, _ = resolve_bags(
        ctx.processed_dir, ctx.dataset, list(inputs.dev_ids), list(ctx.selectors), extraction_ids=ctx.extraction_ids
    )
    if missing:
        raise MissingFeaturesError(len(missing), {"dev": missing})


def _remove_created(run_dir: Path) -> None:
    """Remove the directory THIS invocation created after a failure (only ever inside the runs dir)."""
    runs = experiments_runs_dir().resolve()
    target = run_dir.resolve()
    if target != runs and target.is_relative_to(runs) and target.exists():
        shutil.rmtree(target, ignore_errors=True)


def epochs_from_cv_run(cv_run: CompletedCVRun, rule: Mapping[str, Any]) -> tuple[int, dict[str, Any]]:
    """``(E, epochs_source)`` of the pre-registered refit rule: E = the lower median of THIS CV run's best epochs.

    Shared by the refit and by ``run_ablation --stage refit --dry-run`` (the E preview), so the preview can never
    differ from what the refit trains. A degenerate list raises ``RefitRuleError`` (a ``ValueError``).
    """
    best_epochs = cv_common.cv_best_epochs(cv_run)  # this variant's own CV units (GAP-1)
    epochs = refit_epochs(best_epochs)  # the lower median
    return epochs, {
        "cv_run_id": cv_run.run_id,
        "n_units": len(best_epochs),
        "statistic": "lower_median",
        "best_epochs_sorted": sorted(best_epochs),
    }


def check_temperature_not_at_bound(cv_run: CompletedCVRun) -> None:
    """The pooled temperature of the CV run must have converged inside its bounds (exit 2 otherwise, WR-02)."""
    if cv_run.temperature.get("at_bound") is not False:
        raise CliError(
            EXIT_CONFIG,
            "The CV run's pooled temperature is at its fitting bound; the pre-registered calibration cannot be applied.",
        )


def refit_from_cv_run(
    cfg: Mapping[str, Any],
    cfg_path: Path | str,
    cv_run_dir: Path,
    *,
    model_id: str | None,
    model_version: str | None,
    lease_cfg: tuple[str, float, str | None, float],
    run_dir: Path | None = None,
    run_id: str | None = None,
    cfg_bytes: bytes | None = None,
    context_hook: Callable[[Any], Any] | None = None,
    held_lease: Any = None,
    session_held: bool = False,
    log: Callable[[str], None] = _log,
    seed: int | None = None,
    allow_spent_lock: bool = False,
) -> dict[str, Any]:
    """The refit core (Phase 7 D-28/D-29, protocol v3): refit the variant of ``cv_run_dir`` and return the printed summary.

    One implementation for the ``refit_model.py`` CLI and for ``run_ablation.py --stage refit`` (09-22, Open Question 1
    option a). ``cfg`` is the config (a loaded CV config, or a materialised ablation variant) and ``cfg_path`` the file
    its references resolve against; ``cfg_bytes`` replaces the bytes read from it (the sha and the run directory's
    ``config.yaml``) and is also what the recipe check compares against the CV run's copy. ``context_hook(ctx)`` is applied
    right after the context is built (and its ``model_version`` set): Phase 9 turns it into the variant's context with
    ``runner.variant_context`` (dual-path overrides and the ``ablation`` provenance). ``held_lease`` / ``session_held``:
    the caller already holds the invocation's GPU session (``held_lease`` is its lease, ``None`` when none is required),
    so no second one is opened (one lease per invocation, D-29); the default opens the ONE session of this refit.
    ``run_dir`` / ``run_id`` default to ``<runs>/<stamp>_refit_v0_<config sha8>``. ``model_version`` falls back to
    ``cfg["model_version"]``, then 1.0.0. ``seed`` (16-07, D-08) overrides the refit seed: ``None`` keeps ``split.refit.seed``
    (1337) and every existing output; an explicit value only changes init and subsampling (never the partition) and is the
    ``training.refit.seed`` / ``seeds.refit`` that the contract and the manifest record. ``allow_spent_lock`` (16-35) reads a
    lock whose count is not 0 (the seed refits of a prepared ``--new-test-access`` run); the lock is still only read and a
    count that moves during the run still refuses. Raises :class:`CliError` with the D-05 exit codes of the module docstring; it prints
    nothing to stdout.
    """
    cfg_path = Path(cfg_path)
    held = held_lease is not None or session_held
    lease_mode, lease_wait_s, ollama_host, min_free_gib = lease_cfg
    try:
        validate_lease_mode(lease_mode, str(cfg["training"].get("device", "auto")))
    except GpuLeaseConfigError as exc:
        raise CliError(EXIT_CONFIG, str(exc)) from None

    cv_run = cv_common.load_completed_cv_run(cv_run_dir)
    check_cv_run_config(
        cfg, cv_run, None if cfg_bytes is None else yaml.safe_load(cfg_bytes)
    )  # WR-05: the refit recipe is the CV run's recipe (exit 3)
    inputs = cv_common.load_cv_inputs(cfg, cfg_path, cfg_bytes=cfg_bytes)
    facts = cv_common.check_preregistration("refit", inputs, cfg, cfg_path)  # D-12: chain, shas, git-clean (real)
    rule = facts["refit_rule"]
    if rule is None:
        raise CliError(
            EXIT_CONFIG,
            "A refit needs protocol v3 (the pre-registered refit rule, ADR-38); "
            "record it with run_cv.py --record-refit-rule and commit it first.",
        )
    with _runtime_errors():
        epochs, epochs_source = epochs_from_cv_run(cv_run, rule)  # RefitRuleError is a ValueError -> exit 2
    refit_rule_record = {
        "protocol_version": facts["protocol_version"], **rule, "epochs": epochs, "epochs_source": epochs_source,
    }
    check_temperature_not_at_bound(cv_run)  # WR-02: an unconverged pooled T is not shipped (before the lease)
    run_dir, run_id = _choose_run_dir(run_dir, run_id, inputs)
    lr = cv_common.protocol_learning_rate(inputs)
    pilot_run_id = check_cv_run_matches(inputs, cv_run, lr)
    calibration = build_calibration_block(cv_run.temperature, cv_run.run_id)
    training_cv = build_training_cv_block(inputs, cv_run, lr, pilot_run_id)

    model_id = model_id or cfg.get("refit_model_id")
    if not isinstance(model_id, str) or not model_id:
        raise CliError(EXIT_CONFIG, "No model id: pass --model-id or set refit_model_id in the config.")
    lock_before = cv_common.lock_status(inputs, require_unaccessed=not allow_spent_lock)  # legacy key -> 3, a non-zero count -> 4
    ctx = cv_common.build_cv_context(inputs, cfg, learning_rate=lr)
    model_version = model_version or cfg.get("model_version") or DEFAULT_MODEL_VERSION
    ctx = dataclasses.replace(ctx, model_version=str(model_version))
    if context_hook is not None:
        ctx = context_hook(ctx)  # 09 D-25: the variant's own architecture, selectors, overrides and ablation block
    with _runtime_errors():
        _preflight_features(ctx, inputs)  # exit 6 before the lease and before a run dir exists

    seed = int(seed if seed is not None else inputs.split.refit.seed)
    started = time.monotonic()
    created = False
    try:
        session_cm = (
            contextlib.nullcontext(None) if held
            else _open_session(ctx.training_config.device, (lease_mode, lease_wait_s, ollama_host, min_free_gib))
        )
        with _runtime_errors(), session_cm as session:
            run_dir.parent.mkdir(parents=True, exist_ok=True)
            run_dir.mkdir(exist_ok=False)
            created = True
            (run_dir / "config.yaml").write_bytes(inputs.cfg_bytes)
            refit_ctx = dataclasses.replace(ctx, lease=held_lease if held else session.lease)
            output = run_refit(
                refit_ctx, inputs.split, model_id=model_id, learning_rate=lr, seed=seed,
                calibration=calibration, out_dir=run_dir, training_cv=training_cv, log=log,
                refit_rule=rule, refit_epochs=epochs, epochs_source=epochs_source,
            )
            if session is not None:
                lease_summary = session.summary()
            else:  # the caller's session: only the lease is known here
                lease_summary = {
                    "required": held_lease is not None, "mode": lease_mode,
                    "waited_s": float(getattr(held_lease, "waited_s", 0.0) or 0.0), "unload": None, "headroom": None,
                }
            hold_s = time.monotonic() - started
        if cv_common.sha256_file(inputs.split_path) != inputs.split_sha256:
            raise CliError(EXIT_INTEGRITY, "The frozen split file changed during the run.")
        lock_after = cv_common.read_lock(inputs)
        lock_changed = lock_after["access_count"] != lock_before["access_count"]  # decided BEFORE any 'completed' (CR-01)
        with _runtime_errors():
            guard = evaluate_refit_guard(  # the kept (final) weights, judged by the pre-registered thresholds (GAP-2)
                output.metrics["train"], output.metrics["inner_val"], rule["guard"],
                num_classes=len(inputs.task.class_names),
            )
        if lock_changed:
            status = "refused_test_lock"
        elif not guard["passed"]:
            status = "refused_uninformative"
        else:
            status = "finalizing"  # becomes 'completed' only as the very last write, after the scan
        contract = output.contract
        report = {
            "schema": REFIT_REPORT_SCHEMA,
            "model_id": model_id,
            "model_version": contract.model_version,
            "variant": cfg["variant"],
            "metrics": {**output.metrics, "test": {"status": "locked"}},
            "history": output.report["history"],
            "best_epoch": output.best_epoch,
            "stopped_early": output.stopped_early,
            "selection_metric": output.report["selection_metric"],
            "training_config": output.report["training_config"],
            "model_config": output.report["model_config"],
            "device": output.report["device"],
            "class_weights": output.report["class_weights"],
            "class_weights_note": output.report["class_weights_note"],
            "architecture": output.report["architecture"],
            "encoders": output.report["encoders"],
            "feature_selection": output.report["feature_selection"],
            "learning_rate": lr,
            "seed": seed,
            "refit": contract.training["refit"],
            "refit_rule": refit_rule_record,
            "refit_guard": guard,
            "calibration": calibration,
            "cv_run_id": cv_run.run_id,
            "epoch_seconds": output.epoch_seconds,
            "checkpoint": {"model_id": model_id, "weights_sha256": contract.weights_sha256},
            "config_sha256": inputs.config_sha256,
        }
        _write_json_atomic(run_dir / "report.json", report)
        write_run_manifest(
            run_dir,
            run_id=run_id,
            kind=REFIT_MANIFEST_KIND,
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
            models=[{
                "model_id": model_id,
                "model_version": contract.model_version,
                "role": "refit",
                "weights_sha256": contract.weights_sha256,
            }],
            encoders=list(contract.encoders or []),
            seeds={"refit": seed},
            gpu_lease=_lease_block(lease_summary, hold_s, held=held),
            test_access={
                "status": "locked",
                "test_access_count": int(lock_after["access_count"]),
                "test_set_sha256": lock_after["test_set_sha256"],
            },
            status=status,
            extra={
                "inputs": {
                    "cv_run": {"run_id": cv_run.run_id},
                    "cv_split": {"path": relative_to_repo(inputs.split_path), "sha256": inputs.split_sha256},
                    "eval_protocol": {"sha256": inputs.protocol_sha256},
                    "shared_hparams": {"sha256": inputs.shared_sha256} if inputs.shared_sha256 else None,
                },
                "variant": cfg["variant"],
                "learning_rate": float(lr),
                "cv_run_id": cv_run.run_id,
                "test_lock": _lock_block(lock_before, lock_after),
                "refit": dict(contract.training["refit"]),
                "refit_rule": refit_rule_record,
                "refit_guard": guard,
                "calibration": {"temperature": calibration["temperature"], "source_run_id": cv_run.run_id},
            },
        )
        scan = scan_run_dir(
            run_dir, test_slide_ids=inputs.test_ids, test_patient_keys=inputs.test_patient_keys, check_test_ids=True
        )
        if scan["clean"]:
            update_run_manifest(run_dir, test_ids_absent=True)
        else:
            update_run_manifest(run_dir, test_ids_absent=False, status="refused_test_ids")
            message = "The run directory holds test ids or TCGA identifiers."
            raise CliError(
                EXIT_TEST_REFUSED, message,
                {"error": "test_ids_in_run_dir", "n_test_id_hits": len(scan["test_id_hits"]),
                 "n_identifier_hits": len(scan["identifier_hits"]), "message": message},
            )
        if lock_changed:
            message = "The held-out test lock count changed during the run."
            raise CliError(
                EXIT_TEST_REFUSED, message,
                {"error": "test_access_refused", "reason_code": "test_lock_changed", "message": message},
            )
        if not guard["passed"]:  # the run dir and its checkpoint stay as evidence; they are not registrable
            message = (
                "The refit checkpoint is uninformative under the pre-registered chance-level guard (protocol v3); "
                "it is kept as evidence and is not registrable."
            )
            raise CliError(
                cv_common.EXIT_REFIT_UNINFORMATIVE, message,
                {"error": "refit_uninformative", "failed_checks": guard["failed"], "message": message},
            )
        update_run_manifest(run_dir, status="completed")  # the LAST manifest write (CR-01, T-07-98)
    except BaseException:
        if created and not (run_dir / "run_manifest.json").exists():  # nothing usable was produced: leave no stub
            _remove_created(run_dir)
        raise

    return {
        "run_id": run_id,
        "run_dir": relative_to_repo(run_dir),
        "honesty_level": inputs.honesty_level,
        "model_id": model_id,
        "model_version": contract.model_version,
        "checkpoint": relative_to_repo(output.checkpoint_dir),
        "weights_sha256": contract.weights_sha256,
        "cv_run_id": cv_run.run_id,
        "temperature": calibration["temperature"],
        "learning_rate": lr,
        "best_epoch": output.best_epoch,
        "refit_epochs": epochs,
        "refit_guard_passed": True,
        "kept_epoch": output.best_epoch,
        "test_ids_absent": True,
        "resolved_paths": resolved_paths_summary(run_dir=run_dir, gpu_lock=gpu_lock_path()),
    }


def _run(args: argparse.Namespace) -> int:
    """The CLI: parse the config and the lease, resolve the CV run, call :func:`refit_from_cv_run`, print its summary."""
    cfg_path = cv_common.resolve_arg_path(args.config)
    cfg = cv_common.load_cv_config(cfg_path)
    lease_cfg = cv_common.lease_settings(args, cfg)
    try:
        validate_lease_mode(lease_cfg[0], str(cfg["training"].get("device", "auto")))
    except GpuLeaseConfigError as exc:
        raise CliError(EXIT_CONFIG, str(exc)) from None
    cv_dir = cv_common.resolve_run_ref(args.cv_run)  # a run id or a path inside the runs dir, else exit 2
    summary = refit_from_cv_run(
        cfg, cfg_path, cv_dir, model_id=args.model_id, model_version=args.model_version, lease_cfg=lease_cfg,
        run_dir=args.run_dir, run_id=None, log=_log, seed=args.seed,
    )
    print(json.dumps(summary, indent=2))
    return EXIT_OK


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", required=True, type=Path)
    ap.add_argument("--cv-run", required=True, metavar="RUN", help="run id or run directory of a completed cv_v0 run")
    ap.add_argument("--model-id", default=None, help="default: refit_model_id of the config")
    ap.add_argument(
        "--model-version", default=None,
        help=f"default: model_version of the config, else {DEFAULT_MODEL_VERSION}",
    )
    ap.add_argument(
        "--run-dir", default=None, type=Path,
        help="output directory; must lie inside the experiments runs dir (Phase 9 passes <runs>/refit/<V>)",
    )
    ap.add_argument(
        "--seed", default=None, type=int,
        help="refit seed (init and subsampling only); default: the split's refit seed, today's behaviour",
    )
    add_gpu_lease_arguments(ap, default_min_free_gib=cv_common.DEFAULT_MIN_FREE_VRAM_GIB)
    # None = "not given on the command line", so the config's ``lease:`` block can apply.
    ap.set_defaults(gpu_lease=None, lease_wait_s=None, ollama_host=None, min_free_vram_gib=None)
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return _run(args)
    except CliError as exc:
        print(json.dumps(exc.stderr_payload()), file=sys.stderr)
        return exc.code
    except PathConfigError as exc:  # RunDirError is a subclass
        print(json.dumps({"error": "config", "message": str(exc), "exit_code": EXIT_CONFIG}), file=sys.stderr)
        return EXIT_CONFIG


if __name__ == "__main__":
    sys.exit(main())
