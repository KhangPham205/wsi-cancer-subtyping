"""Site-preserved repeated cross-validation of the V0 baseline on the frozen split (BAS-02; D-14, D-16, D-17).

Thin CLI over :func:`wsi_ai.training.runner.run_cv_unit`: every (repeat, fold) unit of the frozen split is
trained through the Phase 5 ``run_training`` seam inside ONE GPU session per invocation (lease, Ollama unload,
VRAM headroom, then CUDA). Units never acquire the lease themselves.

The held-out test set stays locked (07 D-03): the runner filters to ``split != test`` before any bag is
resolved, reads the test lock only (count must be 0), and finishes by scanning the run directory for test
slide ids, test patient keys, TCGA barcodes and GDC UUIDs.

Run::

    python experiments/run_cv.py --config experiments/configs/tcga_nsclc_v0_cv.yaml --pilot-g
    python experiments/run_cv.py --config experiments/configs/tcga_nsclc_v0_cv.yaml --record-pilot-g <pilot run dir>
    python experiments/run_cv.py --config experiments/configs/tcga_nsclc_v0_cv.yaml
    python experiments/run_cv.py --config experiments/configs/tcga_nsclc_v0_cv.yaml --record-refit-rule <CV run dir>

``--pilot-g`` (protocol v1) trains V0 for every learning rate of the pre-registered grid on every fold of repeat 0
in one GPU session, picks the learning rate with ``protocol.select_learning_rate`` (the only place the rule lives)
and writes ``pilot_g.json``. ``--record-pilot-g`` turns that outcome into protocol v2 and the derived
shared-hparams file (D-12). The CV run (protocol v2) trains every unit, writes ``cv/reproducibility.json`` (its
repeat 0 against the pilot) and then runs ``analyze_cv.py`` in process, so a finished run holds every D-17 file.
``--record-refit-rule`` (07-27; GAP-1, ADR-38) turns the committed v2 into protocol v3 from a COMPLETE CV run that
ran under exactly that v2: ``cv.refit`` becomes the pre-registered refit rule and chance-level guard, one amendment
is appended and the shared-hparams file is not rewritten. It prints the E preview (the lower median of the unit
best epochs) and the chain check; the CV run itself is never modified.

Run directory ``<experiments runs dir>/<YYYYMMDD-HHMM>_cv_v0_<config-sha8>/``::

    run_manifest.json  config.yaml  eval_protocol.yaml
    cv/fold_{k}_rep_{r}/{report.json, oof.jsonl, checkpoint/<prefix>__r{r}f{k}/}
    cv/oof_predictions.jsonl  cv/reproducibility.json  (+ the analyze_cv.py files)

A pilot run directory ``<...>_pilot_g_v0_<config-sha8>/`` holds ``pilot_g.json`` and
``pilot_g/lr{i}/fold_{k}_rep_0/`` (model ids ``<prefix>__pg{i}_r0f{k}``) and never a REPORT.md.

The run directory never holds a copy of ``cv_split_v1.json`` or the extraction registry; their shas are
verified at the start and again at the end.

Exit codes (07 D-05): 0 ok, 1 a unit diverged, 2 usage / config / protocol / preflight, 3 integrity,
4 test access refused or a test id leaked, 5 ``gpu_busy``, 6 missing or non-pinned features. Errors are one
JSON object on stderr; stdout is one JSON summary. Neither 5 nor 6 ever falls back to the CPU. A run whose
held-out lock count changed or whose directory leaked ends with manifest status ``refused_test_lock`` or
``refused_test_ids`` (never ``completed``) and exits 4; ``load_completed_cv_run`` refuses such a run.
"""

from __future__ import annotations

import argparse
import contextlib
import dataclasses
import io
import json
import math
import os
import shutil
import statistics
import sys
import time
from collections.abc import Iterator, Mapping, Sequence
from pathlib import Path
from typing import Any

import numpy as np
import yaml
from wsi_ai.evaluation.cv_analysis import scan_run_dir, unit_metrics
from wsi_ai.evaluation.protocol import (
    PILOT_G_SCHEMA,
    ProtocolError,
    check_amendment,
    check_protocol_chain,
    check_shared_hparams,
    record_pilot_g,
    record_refit_rule,
    select_learning_rate,
)
from wsi_ai.evaluation.refit_rule import RefitRuleError, refit_epochs
from wsi_ai.evaluation.run_manifest import RunManifestError, load_run_manifest, make_run_id, update_run_manifest
from wsi_ai.evaluation.test_lock import TestAccessRefused
from wsi_ai.models.checkpoint import CHECKPOINT_JSON
from wsi_ai.privacy import PrivacyLeakError, assert_public_payload_clean
from wsi_ai.runtime.gpu_lease import GpuBusyError, GpuLeaseConfigError, read_holder
from wsi_ai.runtime.gpu_session import (
    GPU_BUSY_EXIT_CODE,
    add_gpu_lease_arguments,
    gpu_session,
    validate_lease_mode,
)
from wsi_ai.runtime.paths import (
    PathConfigError,
    experiments_runs_dir,
    gpu_lock_path,
    processed_dir,
    raw_data_dir,
    relative_to_repo,
    repo_root,
    resolve_run_dir,
    resolved_paths_summary,
)
from wsi_ai.training.bag_dataset import resolve_bags
from wsi_ai.training.runner import (
    CV_UNIT_REPORT_SCHEMA,
    FeatureIdentityError,
    MissingFeaturesError,
    TrainingDivergedError,
    run_cv_unit,
)

import analyze_cv
import cv_common
from cv_common import (
    EXIT_CONFIG,
    EXIT_INTEGRITY,
    EXIT_ITEMS_FAILED,
    EXIT_MISSING_FEATURES,
    EXIT_OK,
    EXIT_TEST_REFUSED,
    CliError,
    CVInputs,
)


def _write_jsonl_atomic(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".tmp{os.getpid()}")
    try:
        tmp.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _unit_log(message: str) -> None:
    print(message, file=sys.stderr, flush=True)


@contextlib.contextmanager
def _runtime_errors() -> Iterator[None]:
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


def _unit_complete(spec: Any, config_sha256: str) -> bool:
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


def _reset_unit_dir(spec: Any, cv_dir: Path) -> None:
    """Remove the leftovers of an unfinished or failed unit (inside ``<run dir>/cv`` only) before it is retrained."""
    unit_dir = Path(spec.unit_dir).resolve()
    if not unit_dir.is_relative_to(cv_dir.resolve()) or unit_dir == cv_dir.resolve():
        raise CliError(EXIT_INTEGRITY, "A unit directory lies outside the run's cv directory.")
    if unit_dir.exists():
        shutil.rmtree(unit_dir)


def _write_failure(spec: Any, exc: TrainingDivergedError) -> None:
    unit_dir = Path(spec.unit_dir)
    unit_dir.mkdir(parents=True, exist_ok=True)
    record = {"status": "diverged", "stage": exc.stage, "unit": {"repeat": spec.repeat, "fold": spec.fold}}
    (unit_dir / "failure.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")


def _check_no_test_ids(specs: list[Any], inputs: CVInputs) -> None:
    """D-03(c) before anything trains: no unit may carry a held-out slide id in any role (exit 4)."""
    test = set(inputs.test_ids)
    bad = sorted({(s.repeat, s.fold) for s in specs if test & {*s.train_ids, *s.inner_val_ids, *s.outer_val_ids}})
    if bad:
        message = f"{len(bad)} CV unit(s) carry a held-out test slide id; the test set is locked."
        raise CliError(
            EXIT_TEST_REFUSED, message,
            {"error": "test_access_refused", "reason_code": "test_id_in_training_sets", "message": message},
        )


def _preflight_features(ctx: Any, inputs: CVInputs) -> None:
    """Resolve every DEVELOPMENT slide at its pinned extraction before the lease or any training (exit 6)."""
    _, missing, _ = resolve_bags(
        ctx.processed_dir, ctx.dataset, list(inputs.dev_ids), list(ctx.selectors),
        extraction_ids=ctx.extraction_ids,
    )
    if missing:
        raise MissingFeaturesError(len(missing), {"dev": missing})


def _aggregate_oof(run_dir: Path, specs: list[Any], inputs: CVInputs) -> list[dict[str, Any]]:
    """Rebuild ``cv/oof_predictions.jsonl`` from the per-unit ``oof.jsonl`` files (sorted by repeat, fold, slide)."""
    rows: list[dict[str, Any]] = []
    for spec in specs:
        path = Path(spec.unit_dir) / "oof.jsonl"
        if path.is_file():
            rows.extend(_read_jsonl(path))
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
    _write_jsonl_atomic(run_dir / "cv" / "oof_predictions.jsonl", rows)
    return rows


# --------------------------------------------------------------------------- pilot G (D-12, D-18)
PILOT_MANIFEST_KIND = "pilot_g_v0"
PILOT_G_FILE = "pilot_g.json"
PILOT_G_LABEL = "lr-selection pilot (repeat 0) \u2014 not a performance estimate"
PHASE9_UNITS = 126  # Phase 9 CV units (D-18)
DUAL_CACHE_FACTOR = 1.5  # Phase 9 reads two feature caches per bag (E)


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


def _finite(value: Any) -> float | None:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) else None


def _pilot_arm(lr: float, folds: Sequence[int], outcomes: Sequence[Mapping[str, Any] | None]) -> dict[str, Any]:
    """The pilot-g/1.0 block of one learning rate from its fold outcomes (``None`` = the unit diverged).

    Each outcome carries ``fold_auc`` (``None`` when undefined), the unit ``history``, ``best_epoch`` and
    ``unit_seconds``. The mean here is for display only; the choice comes from ``select_learning_rate``.
    """
    aucs = [None if o is None else _finite(o["fold_auc"]) for o in outcomes]
    defined = [a for a in aucs if a is not None]
    history = [h for o in outcomes if o is not None for h in o["history"]]
    epoch_s = [float(h["epoch_seconds"]) for h in history if _finite(h.get("epoch_seconds")) is not None]
    load_s = [float(h["load_seconds"]) for h in history if _finite(h.get("load_seconds")) is not None]
    return {
        "learning_rate": float(lr),
        "folds": [int(k) for k in folds],
        "fold_auc": aucs,
        "mean": float(sum(defined) / len(defined)) if defined else None,
        "n_defined": len(defined),
        "n_undefined": len(aucs) - len(defined),
        "epoch_seconds": (
            {"median": float(np.median(epoch_s)), "p90": float(np.percentile(epoch_s, 90))} if epoch_s else None
        ),
        "load_share": float(sum(load_s) / sum(epoch_s)) if epoch_s and sum(epoch_s) > 0 else None,
        "epochs_run": [None if o is None else len(o["history"]) for o in outcomes],
        "best_epoch": [None if o is None else o["best_epoch"] for o in outcomes],
        "unit_seconds": [None if o is None else float(o["unit_seconds"]) for o in outcomes],
    }


def _pilot_projection(
    arm: Mapping[str, Any], *, n_cv_units: int, n_dev: int, mean_unit_slides: float
) -> dict[str, Any] | None:
    """Hours projected from the chosen arm's median unit time (D-18); ``None`` without a completed unit.

    The refit trains on every development slide (outer-train + inner-val of the refit), so its cost is one
    unit's median seconds scaled by ``n_dev / mean(|unit train| + |unit inner val|)``.
    """
    seconds = [u for u in arm["unit_seconds"] if u is not None]
    if not seconds or mean_unit_slides <= 0:
        return None
    median = float(statistics.median(seconds))
    return {
        "median_unit_seconds": median,
        "v0_cv_hours": n_cv_units * median / 3600.0,
        "refit_hours": median * (n_dev / mean_unit_slides) / 3600.0,
        "phase9_hours": PHASE9_UNITS * median * DUAL_CACHE_FACTOR / 3600.0,
        "basis": f"{n_cv_units} V0 CV units; refit scaled by development slides over mean unit slides; "
                 f"{PHASE9_UNITS} Phase 9 units x {DUAL_CACHE_FACTOR} dual-cache I/O factor",
    }


def _open_session(ctx: Any, lease_cfg: tuple[str, float, str | None, float]) -> Any:
    """The ONE GPU session of an invocation (lease, Ollama unload, VRAM headroom); units never acquire (D-16)."""
    mode, wait_s, ollama_host, min_free_gib = lease_cfg
    return gpu_session(
        device=ctx.training_config.device,
        mode=mode,
        holder_kind="cli",
        holder_id=f"run_cv:{os.getpid()}",
        purpose="cv_training",
        wait_s=wait_s,
        ollama_host=ollama_host,
        min_free_bytes=int(min_free_gib * 1024**3),
    )


def _lease_block(lease_summary: Mapping[str, Any], hold_s: float) -> dict[str, Any]:
    return {
        "mode": "per_invocation" if lease_summary["required"] else "not_required",
        "lease_mode": lease_summary["mode"],
        "wait_s": lease_summary["waited_s"],
        "hold_s": round(hold_s, 3),
        "unload": lease_summary["unload"],
        "headroom": lease_summary["headroom"],
    }


def _lock_block(before: Mapping[str, Any], after: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "task_id": before["task_id"],
        "test_set_sha256": before["test_set_sha256"],
        "lock_file_rel": before["lock_file_rel"],
        "access_count_before": before["access_count"],
        "access_count_after": after["access_count"],
    }


def _create_run_dir(run_id: str, inputs: CVInputs) -> Path:
    """A fresh run directory under the runs dir holding the byte copies of the config and the protocol."""
    run_dir = resolve_run_dir(run_id, must_exist=False)
    if run_dir.exists():
        raise CliError(EXIT_INTEGRITY, "The run directory already exists; refusing to overwrite it.")
    experiments_runs_dir().mkdir(parents=True, exist_ok=True)
    run_dir.mkdir(exist_ok=False)
    (run_dir / "config.yaml").write_bytes(inputs.cfg_bytes)
    (run_dir / "eval_protocol.yaml").write_bytes(inputs.protocol_bytes)
    return run_dir


def _final_scan(run_dir: Path, inputs: CVInputs) -> None:
    """Scan the finished run directory for test ids / TCGA identifiers (exit 4); scan only (CR-01).

    The lock-count comparison is decided by the caller BEFORE the manifest is written. A clean scan records
    ``test_ids_absent``; a dirty one rewrites the status to ``refused_test_ids`` so the run can never load as complete.
    """
    scan = scan_run_dir(
        run_dir, test_slide_ids=inputs.test_ids, test_patient_keys=inputs.test_patient_keys, check_test_ids=True
    )
    if scan["clean"]:
        update_run_manifest(run_dir, test_ids_absent=True)
        return
    update_run_manifest(run_dir, test_ids_absent=False, status="refused_test_ids")
    message = "The run directory holds test ids or TCGA identifiers."
    raise CliError(
        EXIT_TEST_REFUSED, message,
        {"error": "test_ids_in_run_dir", "n_test_id_hits": len(scan["test_id_hits"]),
         "n_identifier_hits": len(scan["identifier_hits"]), "message": message},
    )


def _lock_changed(lock_before: Mapping[str, Any], lock_after: Mapping[str, Any]) -> bool:
    return lock_after["access_count"] != lock_before["access_count"]


def _raise_lock_changed() -> None:
    message = "The held-out test lock count changed during the run."
    raise CliError(
        EXIT_TEST_REFUSED, message,
        {"error": "test_access_refused", "reason_code": "test_lock_changed", "message": message},
    )


def _pilot_g(
    args: argparse.Namespace, cfg: dict[str, Any], cfg_path: Path, lease_cfg: tuple[str, float, str | None, float]
) -> int:
    """``--pilot-g``: V0 x the lr grid x repeat 0 x every fold in one GPU session; the lr comes from the rule only."""
    if args.resume or args.repeats is not None or args.folds is not None:
        raise CliError(
            EXIT_CONFIG, "--pilot-g trains the whole pilot (every fold of repeat 0 for every grid lr); "
            "it takes no --resume, --repeats or --folds."
        )
    inputs = cv_common.load_cv_inputs(cfg, cfg_path)
    cv_common.check_preregistration("pilot_g", inputs, cfg, cfg_path)  # D-12: v1, null lr, shas, git-clean (real)
    protocol = cv_common.load_frozen_protocol(inputs.protocol_path)
    lr_selection = protocol["lr_selection"]
    try:
        grid = [float(g) for g in lr_selection["grid"]]
        repeat = int(lr_selection["repeat"])
        variant = str(lr_selection["variant"])
        refit_fraction = float(protocol["cv"]["refit"]["inner_val_fraction"])
    except (KeyError, TypeError, ValueError):
        raise CliError(EXIT_CONFIG, "The protocol lr_selection or refit block is incomplete.") from None
    if variant != cfg["variant"]:
        raise CliError(EXIT_CONFIG, f"The pilot runs {variant} but the config variant is {cfg['variant']}.")
    if repeat not in {f.repeat for f in inputs.split.folds}:
        raise CliError(EXIT_CONFIG, "The pilot repeat is not a repeat of the frozen split.")

    lock_before = cv_common.lock_status(inputs)  # legacy key -> 3, a non-zero count -> 4
    prefix = cfg["model_id_prefix"]
    run_id = make_run_id(PILOT_MANIFEST_KIND, inputs.config_sha256)
    run_dir = resolve_run_dir(run_id, must_exist=False)
    arms: list[tuple[int, float, Any, list[Any]]] = []
    for index, lr in enumerate(grid):
        ctx = cv_common.build_cv_context(inputs, cfg, learning_rate=lr)
        specs = [
            dataclasses.replace(spec, model_id=f"{prefix}__pg{index}_r{spec.repeat}f{spec.fold}")
            for spec in cv_common.unit_specs(
                inputs.split, repeats=[repeat], folds=None, lr=lr, prefix=prefix,
                base_dir=run_dir / "pilot_g" / f"lr{index}", variant=cfg["variant"],
            )
        ]
        arms.append((index, lr, ctx, specs))
    all_specs = [spec for *_, specs in arms for spec in specs]
    _check_no_test_ids(all_specs, inputs)  # D-03(b)/(c): before any bag is resolved
    with _runtime_errors():
        _preflight_features(arms[0][2], inputs)  # exit 6 before the lease and before a run dir exists
    _create_run_dir(run_id, inputs)

    class_names = list(inputs.task.class_names)
    outcomes: dict[int, list[dict[str, Any] | None]] = {index: [] for index, *_ in arms}
    completed: list[dict[str, Any]] = []
    failed: list[dict[str, Any]] = []
    reports: list[dict[str, Any]] = []
    started = time.monotonic()
    done = 0
    with _runtime_errors(), _open_session(arms[0][2], lease_cfg) as session:
        for index, lr, ctx, specs in arms:
            unit_ctx = dataclasses.replace(ctx, lease=session.lease)
            for spec in specs:
                entry = {"lr": lr, "repeat": spec.repeat, "fold": spec.fold}
                try:
                    result = run_cv_unit(spec, unit_ctx, log=_unit_log)
                except TrainingDivergedError as exc:  # an undefined fold AUC: excluded and counted (D-18)
                    _write_failure(spec, exc)
                    failed.append({**entry, "status": "diverged", "stage": exc.stage})
                    outcomes[index].append(None)
                else:
                    _write_jsonl_atomic(Path(spec.unit_dir) / "oof.jsonl", result.oof_rows)
                    completed.append(entry)
                    reports.append(result.report)
                    outcomes[index].append({
                        "fold_auc": unit_metrics(result.oof_rows, class_names)["roc_auc"],
                        "history": result.report["history"],
                        "best_epoch": result.report["best_epoch"],
                        "unit_seconds": result.unit_seconds,
                    })
                done += 1
                if session.lease is not None:
                    session.lease.update_holder(progress={"done": done, "total": len(all_specs)})
        lease_summary = session.summary()
        hold_s = time.monotonic() - started

    if cv_common.sha256_file(inputs.split_path) != inputs.split_sha256:
        raise CliError(EXIT_INTEGRITY, "The frozen split file changed during the run.")
    per_lr = {str(lr): _pilot_arm(lr, [sp.fold for sp in specs], outcomes[index]) for index, lr, _ctx, specs in arms}
    pilot: dict[str, Any] = {
        "schema": PILOT_G_SCHEMA,
        "run_id": run_id,
        "label": PILOT_G_LABEL,
        "variant": variant,
        "repeat": repeat,
        "grid": grid,
        "per_lr": per_lr,
        "n_units": len(all_specs),
        "n_diverged": len(failed),
        "cv_split_sha256": inputs.split_sha256,
        "test_set_sha256": inputs.split.test_set_sha256,
    }
    undefined = [lr for lr in grid if per_lr[str(lr)]["n_defined"] == 0]
    chosen: float | None = None
    try:
        selection = select_learning_rate(lr_selection, {lr: per_lr[str(lr)]["fold_auc"] for lr in grid})
    except ProtocolError as exc:  # an lr without one defined fold AUC: the mean is undefined (exit 2 below)
        if not undefined:
            raise CliError(EXIT_CONFIG, "; ".join(exc.problems)) from None
        pilot["status"] = "undefined_mean"
        pilot["problems"] = [f"mean fold ROC-AUC is undefined for learning rate {lr:g}" for lr in undefined]
    else:
        chosen = float(selection["chosen_lr"])
        for key, block in selection["per_lr"].items():
            per_lr[key].update({k: block[k] for k in ("mean", "n_defined", "n_undefined")})
        chosen_index = next(index for index, lr, *_ in arms if lr == chosen)
        chosen_specs = arms[chosen_index][3]
        pilot.update(
            status="selected", chosen_lr=chosen, tie=selection["tie"], delta=selection["delta"],
            rule=selection["rule"],
        )
        projection = _pilot_projection(
            per_lr[str(chosen)], n_cv_units=len(inputs.split.folds), n_dev=len(inputs.dev_ids),
            mean_unit_slides=float(np.mean([len(s.train_ids) + len(s.inner_val_ids) for s in chosen_specs])),
        )
        if projection is not None:
            projection["refit_inner_val_fraction"] = refit_fraction
            pilot["projection"] = projection
    _write_json_atomic(run_dir / PILOT_G_FILE, pilot)

    lock_after = cv_common.read_lock(inputs)
    lock_changed = _lock_changed(lock_before, lock_after)  # decided BEFORE a completed manifest exists (CR-01)
    if lock_changed:
        status = "refused_test_lock"
    else:
        status = "completed" if chosen is not None and not failed else "units_failed"
    cv_common.write_cv_manifest(
        run_dir, run_id=run_id, inputs=inputs, lease=_lease_block(lease_summary, hold_s),
        lock=_lock_block(lock_before, lock_after), units_completed=completed, units_failed=failed,
        n_units_total=len(all_specs), reports=reports, learning_rate=chosen, status=status,
        kind=PILOT_MANIFEST_KIND,
        extra={"pilot_g": {"grid": grid, "repeat": repeat, "chosen_lr": chosen, "status": pilot["status"]}},
    )
    _final_scan(run_dir, inputs)
    if lock_changed:
        _raise_lock_changed()
    print(json.dumps({
        "run_id": run_id,
        "run_dir": relative_to_repo(run_dir),
        "honesty_level": inputs.honesty_level,
        "label": PILOT_G_LABEL,
        "n_units": len(all_specs),
        "n_completed": len(completed),
        "n_failed": len(failed),
        "chosen_lr": chosen,
        "tie": pilot.get("tie"),
        "test_ids_absent": True,
        "resolved_paths": resolved_paths_summary(run_dir=run_dir, gpu_lock=gpu_lock_path()),
    }, indent=2))
    if chosen is None:
        message = "The mean fold ROC-AUC is undefined for learning rate(s) " + ", ".join(f"{lr:g}" for lr in undefined)
        raise CliError(
            EXIT_CONFIG, message,
            {"error": "lr_mean_undefined", "learning_rates": undefined, "message": message},
        )
    return EXIT_OK


RECORD_REMINDER = (
    "commit eval_protocol.yaml and the shared-hparams file together before the CV run (D-12)"
)
# ProtocolError problems that name a sha / amendment mismatch (exit 3); every other problem is a state problem (exit 2)
_AMENDMENT_MISMATCH = ("differs from the current file", "does not follow the pre-registered rule", "amendment", "changed")


def _record_pilot_g(args: argparse.Namespace, cfg: dict[str, Any], cfg_path: Path) -> int:
    """``--record-pilot-g RUN_DIR``: the pilot outcome becomes amendment v2 plus the derived shared-hparams file (D-12)."""
    if args.pilot_g or args.preflight or args.check_protocol or args.resume or args.repeats is not None or args.folds is not None:
        raise CliError(
            EXIT_CONFIG, "--record-pilot-g takes only --config; it cannot be combined with --pilot-g, --preflight, "
            "--check-protocol, --resume, --repeats or --folds."
        )
    pilot_dir = resolve_run_dir(args.record_pilot_g)  # a direct child of the runs dir, else exit 2
    try:
        manifest = load_run_manifest(pilot_dir)
    except RunManifestError as exc:
        raise CliError(EXIT_CONFIG, str(exc)) from None
    if manifest.get("kind") != PILOT_MANIFEST_KIND:
        raise CliError(EXIT_CONFIG, f"The run directory is not a {PILOT_MANIFEST_KIND} run (kind {manifest.get('kind')!r}).")
    inputs = cv_common.load_cv_inputs(cfg, cfg_path)
    if inputs.real and manifest.get("honesty_level") != "TRAINED-ON-REAL":
        raise CliError(EXIT_CONFIG, "A real cohort records only a TRAINED-ON-REAL pilot run.")
    if manifest.get("test_ids_absent") is not True:
        raise CliError(EXIT_TEST_REFUSED, "The pilot run was not verified free of test ids.")
    try:
        summary = json.loads((pilot_dir / PILOT_G_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise CliError(EXIT_CONFIG, "The pilot run has no readable pilot_g.json.") from None
    if not isinstance(summary, dict):
        raise CliError(EXIT_CONFIG, "pilot_g.json must be a JSON object.")
    if summary.get("cv_split_sha256") != inputs.split_sha256:
        raise CliError(EXIT_INTEGRITY, "The pilot was run on another frozen split file than the configured one.")
    if summary.get("test_set_sha256") != inputs.split.test_set_sha256:
        raise CliError(EXIT_INTEGRITY, "The pilot was run against another held-out set than the configured split's.")
    if inputs.real and not cv_common.git_tracked_and_clean(inputs.protocol_path):
        raise CliError(EXIT_CONFIG, "The v1 protocol must be tracked by git and clean before it is amended.")
    try:
        record_pilot_g(inputs.protocol_path, pilot_dir, shared_hparams_out=inputs.shared_path)
    except ProtocolError as exc:
        text = "; ".join(exc.problems)
        raise CliError(EXIT_INTEGRITY if any(k in text for k in _AMENDMENT_MISMATCH) else EXIT_CONFIG, text) from None

    # re-load both files and check them as the CV run will
    v2 = cv_common.load_frozen_protocol(inputs.protocol_path)
    v2_sha = cv_common.sha256_file(inputs.protocol_path)
    try:
        v1 = yaml.safe_load((pilot_dir / "eval_protocol.yaml").read_bytes())
    except (OSError, yaml.YAMLError):
        raise CliError(EXIT_INTEGRITY, "The pilot run's protocol copy cannot be read back.") from None
    amendment_problems = check_amendment(v1, v2) if isinstance(v1, Mapping) else ["the pilot protocol copy is not a mapping"]
    shared_problems = check_shared_hparams(v2, inputs.shared_path, protocol_sha256=v2_sha)
    if amendment_problems or shared_problems:
        raise CliError(EXIT_INTEGRITY, "; ".join([*amendment_problems, *shared_problems]))
    print(RECORD_REMINDER, file=sys.stderr, flush=True)
    print(json.dumps({
        "pilot_run_id": pilot_dir.name,
        "protocol_version": v2["protocol_version"],
        "learning_rate": v2["shared_hparams"]["learning_rate"],
        "v2_sha256": v2_sha,
        "shared_hparams_sha256": cv_common.sha256_file(inputs.shared_path),
        "check_amendment": amendment_problems,
        "reminder": RECORD_REMINDER,
    }, indent=2))
    return EXIT_OK


RECORD_V3_REMINDER = (
    "Review the v2 -> v3 diff, then commit experiments/configs/eval_protocol.yaml together with the ADR-38 entry "
    "of docs/DECISIONS.md in ONE commit before any refit."
)


def _record_refit_rule(args: argparse.Namespace, cfg: dict[str, Any], cfg_path: Path) -> int:
    """``--record-refit-rule RUN_DIR``: the committed v2 plus a complete CV run become protocol v3 (GAP-1; D-12; ADR-38).

    The CV run is only read: it must be a complete ``cv_v0`` run (``load_completed_cv_run``) whose split and
    held-out shas equal the config's. The E preview is computed BEFORE anything is written, so a run whose unit
    reports disagree with its summary leaves v2 in place. The shared-hparams file is not rewritten (v3 changes
    only ``cv.refit``; ``check_shared_hparams`` accepts the v2 sha it names).
    """
    if args.preflight or args.check_protocol or args.resume or args.repeats is not None or args.folds is not None:
        raise CliError(
            EXIT_CONFIG, "--record-refit-rule takes only --config; it cannot be combined with --preflight, "
            "--check-protocol, --resume, --repeats or --folds."
        )
    cv_dir = resolve_run_dir(args.record_refit_rule)  # a direct child of the runs dir, else exit 2 (R-25)
    inputs = cv_common.load_cv_inputs(cfg, cfg_path)
    cv_run = cv_common.load_completed_cv_run(cv_dir)  # complete, test-id-clean, no recorded access (exit 2 / 4)
    manifest = cv_run.manifest
    if inputs.real and manifest.get("honesty_level") != "TRAINED-ON-REAL":
        raise CliError(EXIT_CONFIG, "A real cohort records the refit rule only from a TRAINED-ON-REAL CV run.")
    run_inputs = manifest.get("inputs") if isinstance(manifest.get("inputs"), Mapping) else {}
    run_split = run_inputs.get("cv_split") if isinstance(run_inputs.get("cv_split"), Mapping) else {}
    recorded_split = manifest.get("split") if isinstance(manifest.get("split"), Mapping) else {}
    if run_split.get("sha256") != inputs.split_sha256:
        raise CliError(EXIT_INTEGRITY, "The CV run was made on another frozen split file than the configured one.")
    if recorded_split.get("test_set_sha256") != inputs.split.test_set_sha256:
        raise CliError(EXIT_INTEGRITY, "The CV run was made against another held-out set than the configured split's.")
    try:
        preview = refit_epochs(cv_common.cv_best_epochs(cv_run))
    except RefitRuleError as exc:
        raise CliError(EXIT_INTEGRITY, str(exc)) from None
    if inputs.real and not cv_common.git_tracked_and_clean(inputs.protocol_path):
        raise CliError(EXIT_CONFIG, "The v2 protocol must be tracked by git and clean before the refit rule is recorded.")
    try:
        record_refit_rule(inputs.protocol_path, cv_dir)
    except ProtocolError as exc:
        raise CliError(EXIT_INTEGRITY if exc.kind == "integrity" else EXIT_CONFIG, "; ".join(exc.problems)) from None

    # re-load the file and check it as every CLI will: the chain through both run copies, then the shared hparams
    v3 = cv_common.load_frozen_protocol(inputs.protocol_path)
    v3_sha = cv_common.sha256_file(inputs.protocol_path)
    copies = cv_common.load_chain_copies(v3)
    chain_problems = check_protocol_chain(v3, v1=copies.v1, v2=copies.v2)
    shared_problems = check_shared_hparams(v3, inputs.shared_path, protocol_sha256=v3_sha)
    if chain_problems or shared_problems:
        raise CliError(EXIT_INTEGRITY, "; ".join([*chain_problems, *shared_problems]))
    cv_common.verify_amendment(v3, split_sha256=inputs.split_sha256, test_set_sha256=inputs.split.test_set_sha256)
    print(RECORD_V3_REMINDER, file=sys.stderr, flush=True)
    print(json.dumps({
        "cv_run_id": cv_dir.name,
        "protocol_version": v3["protocol_version"],
        "v3_sha256": v3_sha,
        "from_sha256": v3["amendments"][-1]["from_sha256"],
        "refit": v3["cv"]["refit"],
        "refit_epochs_preview": preview,
        "check_protocol_chain": chain_problems,
        "reminder": RECORD_V3_REMINDER,
    }, indent=2))
    return EXIT_OK


# --------------------------------------------------------------------------- reproducibility and analysis (D-17, D-18)
REPRODUCIBILITY_THRESHOLD = 0.02
_FLAG_EPS = 1e-12  # float guard: |delta| = 0.02 (0.82 - 0.80 is 0.020000000000000018) is not "> 0.02"


def reproducibility_payload(
    pilot_run_id: str, cv_aucs: Mapping[int, Any], pilot_aucs: Mapping[int, Any] | None
) -> dict[str, Any]:
    """``cv/reproducibility.json``: repeat 0 of this CV run against the pilot's chosen-lr arm (a flag, not a gate).

    ``cv_aucs`` / ``pilot_aucs`` map a fold index to its outer-val ROC-AUC (``None`` = undefined); a fold with an
    undefined AUC on either side is listed but not compared. ``pilot_aucs=None`` means the pilot summary carries
    no usable fold AUCs (``comparable`` false, nothing flagged).
    """
    pilot = dict(pilot_aucs) if pilot_aucs is not None else {}
    folds: list[dict[str, Any]] = []
    for fold in sorted(set(cv_aucs) | set(pilot)):
        cv_auc, pilot_auc = _finite(cv_aucs.get(fold)), _finite(pilot.get(fold))
        delta = abs(cv_auc - pilot_auc) if cv_auc is not None and pilot_auc is not None else None
        folds.append({"fold": int(fold), "cv_auc": cv_auc, "pilot_auc": pilot_auc, "abs_delta": delta})
    deltas = [f["abs_delta"] for f in folds if f["abs_delta"] is not None]
    max_delta = max(deltas) if deltas else None
    return {
        "pilot_run_id": pilot_run_id,
        "comparable": max_delta is not None,
        "folds": folds,
        "max_abs_delta": max_delta,
        "threshold": REPRODUCIBILITY_THRESHOLD,
        "flagged": max_delta is not None and max_delta > REPRODUCIBILITY_THRESHOLD + _FLAG_EPS,
        "note": "flag, not a gate (EVALUATION \u00a78 eng. 8)",
    }


def _pilot_fold_aucs(pilot_run_id: str, learning_rate: float) -> dict[int, Any] | None:
    """The pilot's fold AUCs of the arm with ``learning_rate`` (``None`` when its summary has no such arm)."""
    try:
        summary = json.loads((resolve_run_dir(pilot_run_id) / PILOT_G_FILE).read_text(encoding="utf-8"))
    except (PathConfigError, OSError, ValueError):
        return None
    per_lr = summary.get("per_lr") if isinstance(summary, dict) else None
    if not isinstance(per_lr, dict):
        return None
    for key, arm in per_lr.items():
        try:
            same = float(key) == float(learning_rate)
        except ValueError:
            continue
        if same and isinstance(arm, dict) and isinstance(arm.get("fold_auc"), list):
            aucs = arm["fold_auc"]
            folds = arm["folds"] if isinstance(arm.get("folds"), list) and len(arm["folds"]) == len(aucs) else range(len(aucs))
            return dict(zip(folds, aucs, strict=True))
    return None


def _write_reproducibility(
    run_dir: Path, inputs: CVInputs, specs: Sequence[Any], learning_rate: float
) -> dict[str, Any]:
    """Compare repeat 0 of this run with the pilot of the protocol's amendment and write ``cv/reproducibility.json``."""
    protocol = cv_common.load_frozen_protocol(inputs.protocol_path)
    pilot_run_id = str(protocol["amendments"][-1]["pilot_run_id"])
    class_names = list(inputs.task.class_names)
    cv_aucs: dict[int, Any] = {}
    for spec in specs:
        if spec.repeat == 0:  # the repeat the pilot ran (lr_selection.repeat, D-18)
            cv_aucs[spec.fold] = unit_metrics(_read_jsonl(Path(spec.unit_dir) / "oof.jsonl"), class_names)["roc_auc"]
    payload = reproducibility_payload(pilot_run_id, cv_aucs, _pilot_fold_aucs(pilot_run_id, learning_rate))
    _write_json_atomic(run_dir / "cv" / "reproducibility.json", payload)
    return payload


def _run_analysis(run_dir: Path, args: argparse.Namespace) -> dict[str, Any]:
    """``analyze_cv.main`` in process (its stdout / stderr captured); a non-zero code is propagated as a CliError."""
    argv = ["--run", str(run_dir), "--n-boot", str(args.n_boot), "--probe-permutations", str(args.probe_permutations)]
    if args.qc_csv is not None:
        argv += ["--qc-csv", str(args.qc_csv)]
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = analyze_cv.main(argv)
    if code != EXIT_OK:
        lines = err.getvalue().strip().splitlines()
        try:
            payload = json.loads(lines[-1])
        except (IndexError, ValueError):
            payload = {"error": "analysis_failed", "message": "analyze_cv.py failed", "exit_code": code}
        raise CliError(code, str(payload.get("message", "analyze_cv.py failed")), payload)
    return json.loads(out.getvalue())


def _preflight(args: argparse.Namespace, cfg: dict[str, Any], cfg_path: Path) -> int:
    """``--preflight``: one PASS/FAIL line per item, exit 0 / 2 (3 integrity, 4 locked count). Never touches CUDA."""
    mode = "pilot_g" if args.pilot_g else "cv"
    report = cv_common.Report()
    report.ok("config", f"{cfg_path.name} (run_kind cv, test_policy locked)")
    try:
        inputs = cv_common.load_cv_inputs(cfg, cfg_path)
    except CliError as exc:
        report.fail("inputs", str(exc), exc.code)
        print(report.text())
        return report.exit_code
    report.ok(
        "inputs",
        f"{len(inputs.dev_ids)} development slide(s), {len(inputs.test_ids)} held-out slide(s) (never opened); "
        f"split sha256 {inputs.split_sha256}",
    )
    if inputs.split_pinned:
        report.ok("split_pin", "cv.split_sha256 matches the split file")
    elif mode == "pilot_g":
        report.fail("split_pin", "cv.split_sha256 is null; pilot G needs it pinned")
    else:
        report.ok("split_pin", "cv.split_sha256 is null (synthetic cohort)")
    report.run(
        f"protocol[{mode}]",
        lambda: "protocol v{protocol_version} sha256 {protocol_sha256}; training defaults sha256 {training_defaults_sha256}".format(
            **cv_common.check_preregistration(mode, inputs, cfg, cfg_path)
        ),
    )
    report.run("legacy_lock", lambda: cv_common.check_no_legacy_lock(inputs) or "no lock file named after the split sha")
    try:
        lock = cv_common.read_lock(inputs)
    except CliError as exc:
        report.fail("test_lock", str(exc), exc.code)
    else:
        line = f"{lock['lock_file_rel']} key=test_set_sha256 access_count={lock['access_count']}"
        if lock["access_count"] == 0:
            report.ok("test_lock", line)
        else:
            report.fail("test_lock", line, cv_common.EXIT_TEST_REFUSED)
    lock_path = gpu_lock_path()
    default_lock = repo_root() / "data" / "jobs" / "gpu.lock"
    if os.environ.get("WSI_JOBS_DIR") or lock_path == default_lock:
        report.ok("gpu_lock", str(lock_path))
    else:
        report.fail("gpu_lock", f"{lock_path} is not the repository default {default_lock}")
    holder = read_holder(lock_path)
    report.ok(
        "gpu_holder",
        "none" if holder is None else f"{holder.holder_kind} {holder.holder_id} pid={holder.pid} purpose={holder.purpose}",
    )

    def features() -> str:
        selectors, _ = cv_common.build_selectors(inputs)
        _, missing, _ = resolve_bags(
            processed_dir(), inputs.dataset, list(inputs.dev_ids), list(selectors), extraction_ids=inputs.pins
        )
        if missing:
            raise CliError(cv_common.EXIT_CONFIG, f"{len(missing)} development slide(s) have no pinned feature cache")
        return f"all {len(inputs.dev_ids)} development slides resolve at their pinned extraction"

    report.run("features", features)
    if inputs.real:
        qc_path = cv_common.resolve_arg_path(args.qc_csv) if args.qc_csv else raw_data_dir() / "tcga_nsclc" / "qc" / "slides_qc.csv"

        def qc() -> str:
            try:
                header = qc_path.read_text(encoding="utf-8").splitlines()[0].split(",")
            except (OSError, IndexError):
                raise CliError(cv_common.EXIT_CONFIG, "slides_qc.csv is not readable") from None
            absent = [c for c in cv_common.QC_REQUIRED_COLUMNS if c not in header]
            if absent:
                raise CliError(cv_common.EXIT_CONFIG, f"slides_qc.csv lacks the acquisition column(s) {absent}")
            return "acquisition columns present"

        report.run("qc_csv", qc)
    print(report.text())
    return report.exit_code


def _check_protocol(cfg: dict[str, Any], cfg_path: Path) -> int:
    report = cv_common.check_protocol(cfg, cfg_path)
    print(report.text())
    return report.exit_code


def _run(args: argparse.Namespace) -> int:
    cfg_path = cv_common.resolve_arg_path(args.config)
    cfg = cv_common.load_cv_config(cfg_path)
    if args.record_pilot_g is not None:
        return _record_pilot_g(args, cfg, cfg_path)
    if args.record_refit_rule is not None:
        return _record_refit_rule(args, cfg, cfg_path)
    if args.check_protocol:
        return _check_protocol(cfg, cfg_path)
    lease_mode, lease_wait_s, ollama_host, min_free_gib = cv_common.lease_settings(args, cfg)
    try:
        validate_lease_mode(lease_mode, str(cfg["training"].get("device", "auto")))
    except GpuLeaseConfigError as exc:
        raise CliError(EXIT_CONFIG, str(exc)) from None
    resume_dir = resolve_run_dir(args.resume) if args.resume else None  # direct child of the runs dir, else exit 2
    if resume_dir is not None and not args.preflight:
        try:
            same_config = cv_common.sha256_file(resume_dir / "config.yaml") == cv_common.sha256_file(cfg_path)
        except OSError:
            same_config = False
        if not same_config:
            raise CliError(EXIT_INTEGRITY, "--resume: the run directory was created from another config (sha mismatch).")

    if args.preflight:
        return _preflight(args, cfg, cfg_path)
    if args.pilot_g:
        return _pilot_g(args, cfg, cfg_path, (lease_mode, lease_wait_s, ollama_host, min_free_gib))
    inputs = cv_common.load_cv_inputs(cfg, cfg_path)
    cv_common.check_preregistration("cv", inputs, cfg, cfg_path)  # D-12: v2, amendment, shas, git-clean (real)
    repeats = cv_common.parse_index_list(args.repeats, upper=inputs.split.config.n_repeats, name="repeats")
    folds = cv_common.parse_index_list(args.folds, upper=inputs.split.config.n_folds, name="folds")
    lr = cv_common.protocol_learning_rate(inputs)
    lock_before = cv_common.lock_status(inputs)  # legacy key -> 3, a non-zero count -> 4
    ctx = cv_common.build_cv_context(inputs, cfg, learning_rate=lr)

    run_id = resume_dir.name if resume_dir is not None else make_run_id(cv_common.CV_MANIFEST_KIND, inputs.config_sha256)
    run_dir = resume_dir if resume_dir is not None else resolve_run_dir(run_id, must_exist=False)
    specs = cv_common.unit_specs(
        inputs.split, repeats=repeats, folds=folds, lr=lr, prefix=cfg["model_id_prefix"],
        base_dir=run_dir / "cv", variant=cfg["variant"],
    )
    _check_no_test_ids(specs, inputs)  # D-03(b)/(c): before any bag is resolved
    with _runtime_errors():
        _preflight_features(ctx, inputs)  # exit 6 before the lease and before a run dir exists

    if resume_dir is None:
        _create_run_dir(run_id, inputs)
    else:
        try:
            same_protocol = (run_dir / "eval_protocol.yaml").read_bytes() == inputs.protocol_bytes
        except OSError:
            same_protocol = False
        if not same_protocol:
            raise CliError(EXIT_INTEGRITY, "--resume: the protocol changed since the run directory was created.")

    completed: list[dict[str, Any]] = []
    failed: list[dict[str, Any]] = []
    resumed: list[dict[str, Any]] = []
    started = time.monotonic()
    with _runtime_errors(), _open_session(  # ONE session per invocation: units never acquire (D-16)
        ctx, (lease_mode, lease_wait_s, ollama_host, min_free_gib)
    ) as session:
        unit_ctx = dataclasses.replace(ctx, lease=session.lease)
        for index, spec in enumerate(specs, 1):
            entry = {"repeat": spec.repeat, "fold": spec.fold}
            if _unit_complete(spec, inputs.config_sha256):
                resumed.append(entry)
                completed.append(entry)
            else:
                _reset_unit_dir(spec, run_dir / "cv")
                try:
                    result = run_cv_unit(spec, unit_ctx, log=_unit_log)
                except TrainingDivergedError as exc:  # record the unit and go on (07-16 WR-02 decision)
                    _write_failure(spec, exc)
                    failed.append({**entry, "status": "diverged", "stage": exc.stage})
                else:
                    _write_jsonl_atomic(Path(spec.unit_dir) / "oof.jsonl", result.oof_rows)
                    completed.append(entry)
            if session.lease is not None:
                session.lease.update_holder(progress={"done": index, "total": len(specs)})
        lease_summary = session.summary()
        hold_s = time.monotonic() - started

    if cv_common.sha256_file(inputs.split_path) != inputs.split_sha256:
        raise CliError(EXIT_INTEGRITY, "The frozen split file changed during the run.")
    done = {(u["repeat"], u["fold"]) for u in completed}
    done_specs = [sp for sp in specs if (sp.repeat, sp.fold) in done]
    _aggregate_oof(run_dir, done_specs, inputs)

    reports = [json.loads((Path(sp.unit_dir) / "report.json").read_text(encoding="utf-8")) for sp in done_specs]
    lock_after = cv_common.read_lock(inputs)
    lock_changed = _lock_changed(lock_before, lock_after)  # decided BEFORE a completed manifest exists (CR-01)
    if lock_changed:
        status = "refused_test_lock"
    else:
        status = "units_failed" if failed else "completed"
    cv_common.write_cv_manifest(
        run_dir, run_id=run_id, inputs=inputs, lease=_lease_block(lease_summary, hold_s),
        lock=_lock_block(lock_before, lock_after), units_completed=completed,
        units_failed=failed, n_units_total=len(inputs.split.folds), units_resumed=resumed, reports=reports,
        learning_rate=lr, status=status,
    )
    reproducibility = analysis = None
    complete = not failed and len(completed) == len(inputs.split.folds)
    if complete and not lock_changed:  # a complete run finishes with its analysis (D-17); a refused one writes none
        reproducibility = _write_reproducibility(run_dir, inputs, specs, lr)
        analysis = _run_analysis(run_dir, args)
    _final_scan(run_dir, inputs)
    if lock_changed:
        _raise_lock_changed()
    print(json.dumps({
        "run_id": run_id,
        "run_dir": relative_to_repo(run_dir),
        "honesty_level": inputs.honesty_level,
        "n_units": len(specs),
        "n_completed": len(completed),
        "n_resumed_skipped": len(resumed),
        "n_failed": len(failed),
        "test_ids_absent": True,
        "reproducibility": None if reproducibility is None else {
            "max_abs_delta": reproducibility["max_abs_delta"], "flagged": reproducibility["flagged"],
        },
        "analysis": None if analysis is None else {"files": analysis["files"]},
        "resolved_paths": resolved_paths_summary(run_dir=run_dir, gpu_lock=gpu_lock_path()),
    }, indent=2))
    if failed:
        message = f"{len(failed)} CV unit(s) diverged; the run continued and recorded them."
        raise CliError(
            EXIT_ITEMS_FAILED, message,
            {"error": "training_diverged", "n_failed": len(failed), "units": failed, "message": message},
        )
    return EXIT_OK


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", required=True, type=Path)
    ap.add_argument("--repeats", default=None, help="comma list of repeat indices (default: all)")
    ap.add_argument("--folds", default=None, help="comma list or inclusive range of fold indices, e.g. 0-4")
    ap.add_argument("--resume", default=None, metavar="RUN_DIR", help="continue a run directory of the same config")
    ap.add_argument("--preflight", action="store_true", help="PASS/FAIL checks without training or CUDA")
    ap.add_argument("--check-protocol", action="store_true", help="validate the frozen protocol and its pins")
    pilot = ap.add_mutually_exclusive_group()
    pilot.add_argument(
        "--pilot-g", action="store_true",
        help="pilot G (protocol v1): train V0 for every grid lr on every fold of repeat 0 and pick the lr by the "
        "pre-registered rule; with --preflight: check the pilot-G state only",
    )
    pilot.add_argument(
        "--record-pilot-g", default=None, metavar="RUN_DIR",
        help="record a pilot_g_v0 run as protocol v2 and the derived shared-hparams file (D-12)",
    )
    pilot.add_argument(
        "--record-refit-rule", default=None, metavar="RUN_DIR",
        help="record the committed v2 as protocol v3 (the pre-registered refit rule and guard, ADR-38) from a "
        "complete cv_v0 run that ran under that v2",
    )
    ap.add_argument("--qc-csv", default=None, type=Path, help="slides_qc.csv for the preflight and the analysis (real cohorts)")
    # speed-ups for synthetic tests; the defaults are the pre-registered values (D-20, D-24) of analyze_cv.py
    ap.add_argument("--n-boot", default=analyze_cv.DEFAULT_N_BOOT, type=int, help=argparse.SUPPRESS)
    ap.add_argument(
        "--probe-permutations", default=analyze_cv.DEFAULT_PROBE_PERMUTATIONS, type=int, help=argparse.SUPPRESS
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
