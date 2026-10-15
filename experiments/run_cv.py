"""Site-preserved repeated cross-validation of the V0 baseline on the frozen split (BAS-02; D-14, D-16, D-17).

Thin CLI over :func:`wsi_ai.training.runner.run_cv_unit`: every (repeat, fold) unit of the frozen split is
trained through the Phase 5 ``run_training`` seam inside ONE GPU session per invocation (lease, Ollama unload,
VRAM headroom, then CUDA). Units never acquire the lease themselves.

The held-out test set stays locked (07 D-03): the runner filters to ``split != test`` before any bag is
resolved, reads the test lock only (count must be 0), and finishes by scanning the run directory for test
slide ids, test patient keys, TCGA barcodes and GDC UUIDs.

Run::

    python experiments/run_cv.py --config experiments/configs/tcga_nsclc_v0_cv.yaml

Run directory ``<experiments runs dir>/<YYYYMMDD-HHMM>_cv_v0_<config-sha8>/``::

    run_manifest.json  config.yaml  eval_protocol.yaml
    cv/fold_{k}_rep_{r}/{report.json, oof.jsonl, checkpoint/<prefix>__r{r}f{k}/}
    cv/oof_predictions.jsonl

The run directory never holds a copy of ``cv_split_v1.json`` or the extraction registry; their shas are
verified at the start and again at the end.

Exit codes (07 D-05): 0 ok, 1 a unit diverged, 2 usage / config / protocol / preflight, 3 integrity,
4 test access refused or a test id leaked, 5 ``gpu_busy``, 6 missing or non-pinned features. Errors are one
JSON object on stderr; stdout is one JSON summary. Neither 5 nor 6 ever falls back to the CPU.
"""

from __future__ import annotations

import argparse
import contextlib
import dataclasses
import json
import os
import shutil
import sys
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from wsi_ai.evaluation.cv_analysis import scan_run_dir
from wsi_ai.evaluation.run_manifest import make_run_id, update_run_manifest
from wsi_ai.evaluation.test_lock import TestAccessRefused
from wsi_ai.models.checkpoint import CHECKPOINT_JSON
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
    inputs = cv_common.load_cv_inputs(cfg, cfg_path)
    if args.pilot_g:
        raise CliError(EXIT_CONFIG, "--pilot-g is a preflight / check mode in this CLI version; the pilot run comes in 07-17.")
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
        if run_dir.exists():
            raise CliError(EXIT_INTEGRITY, "The run directory already exists; refusing to overwrite it.")
        experiments_runs_dir().mkdir(parents=True, exist_ok=True)
        run_dir.mkdir(exist_ok=False)
        (run_dir / "config.yaml").write_bytes(inputs.cfg_bytes)
        (run_dir / "eval_protocol.yaml").write_bytes(inputs.protocol_bytes)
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
    with _runtime_errors(), gpu_session(  # ONE session per invocation: units never acquire (D-16)
        device=ctx.training_config.device,
        mode=lease_mode,
        holder_kind="cli",
        holder_id=f"run_cv:{os.getpid()}",
        purpose="cv_training",
        wait_s=lease_wait_s,
        ollama_host=ollama_host,
        min_free_bytes=int(min_free_gib * 1024**3),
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
    lock = {
        "task_id": lock_before["task_id"],
        "test_set_sha256": lock_before["test_set_sha256"],
        "lock_file_rel": lock_before["lock_file_rel"],
        "access_count_before": lock_before["access_count"],
        "access_count_after": lock_after["access_count"],
    }
    lease_block = {
        "mode": "per_invocation" if lease_summary["required"] else "not_required",
        "lease_mode": lease_summary["mode"],
        "wait_s": lease_summary["waited_s"],
        "hold_s": round(hold_s, 3),
        "unload": lease_summary["unload"],
        "headroom": lease_summary["headroom"],
    }
    cv_common.write_cv_manifest(
        run_dir, run_id=run_id, inputs=inputs, lease=lease_block, lock=lock, units_completed=completed,
        units_failed=failed, n_units_total=len(inputs.split.folds), units_resumed=resumed, reports=reports,
        learning_rate=lr, status="units_failed" if failed else "completed",
    )
    scan = scan_run_dir(
        run_dir, test_slide_ids=inputs.test_ids, test_patient_keys=inputs.test_patient_keys, check_test_ids=True
    )
    update_run_manifest(run_dir, test_ids_absent=bool(scan["clean"]))
    if not scan["clean"]:
        message = "The run directory holds test ids or TCGA identifiers."
        raise CliError(
            EXIT_TEST_REFUSED, message,
            {"error": "test_ids_in_run_dir", "n_test_id_hits": len(scan["test_id_hits"]),
             "n_identifier_hits": len(scan["identifier_hits"]), "message": message},
        )
    if lock_after["access_count"] != lock_before["access_count"]:
        message = "The held-out test lock count changed during the run."
        raise CliError(
            EXIT_TEST_REFUSED, message,
            {"error": "test_access_refused", "reason_code": "test_lock_changed", "message": message},
        )
    print(json.dumps({
        "run_id": run_id,
        "run_dir": relative_to_repo(run_dir),
        "honesty_level": inputs.honesty_level,
        "n_units": len(specs),
        "n_completed": len(completed),
        "n_resumed_skipped": len(resumed),
        "n_failed": len(failed),
        "test_ids_absent": True,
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
    ap.add_argument("--pilot-g", action="store_true", help="with --preflight: check the pilot-G (protocol v1) state")
    ap.add_argument("--qc-csv", default=None, type=Path, help="slides_qc.csv for the preflight (real cohorts)")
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
