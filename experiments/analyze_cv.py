"""CPU-only analysis of a completed cross-validation run directory (BAS-03; D-17, D-20..D-27).

Turns ``<run dir>/cv/oof_predictions.jsonl`` into its labelled analysis and a ``REPORT.md`` that is rendered from
the JSON files only::

    python experiments/analyze_cv.py --run <run id or run dir> [--qc-csv PATH] [--summary-md PATH]

Writes, atomically and deterministically (``json.dumps(indent=2, sort_keys=True)``, no wall-clock value inside a
JSON file, so a rerun is byte-identical)::

    cv/summary.json  calibration/{temperature.json, oof_reliability.json}
    bias/{site_probe.json, scanner_probe.json, confounder_baselines.json, strata.json}  REPORT.md

``--skip-probes`` writes no probe file (and removes one left by an earlier analysis) and records
``run_manifest.analysis.probes = "skipped"``.

The CLI never initialises CUDA and never opens a held-out slide: it reads the run's out-of-fold rows, the label
table, the frozen split and registry (their shas are re-checked against ``run_manifest.inputs``) and, for the bias
checks, the pinned feature caches of the DEVELOPMENT slides. Every JSON it writes passes the registry privacy
profile; the report additionally passes the internal-id scan. After writing, the run directory is scanned for test
ids and TCGA identifiers again and ``run_manifest.test_ids_absent`` is updated.

Exit codes (07 D-05): 0 ok, 2 usage / config / an incomplete run, 3 integrity (sha mismatch, OOF that breaks the
once-per-repeat rule, a site leak in a baseline), 4 a test id or identifier found in the run directory or the
report. Timings are printed on stdout only.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import os
import sys
import time
from pathlib import Path
from typing import Any

import yaml
from wsi_ai.datasets.cohort_batch import COHORT_FEATURES_FILE, load_cohort_features
from wsi_ai.evaluation.bias import (
    MISSING_LEVEL,
    confounder_baselines,
    load_acquisition_metadata,
    mean_pooled_features,
    scanner_probe,
    site_probe,
    stratified_metrics,
)
from wsi_ai.evaluation.cv_analysis import (
    MODEL_SELECTION_LABEL,
    SYNTHETIC_BANNER,
    cv_test_train_ratio,
    fit_and_crossfit_temperature,
    load_oof,
    render_report_md,
    scan_run_dir,
    summarize_cv,
)
from wsi_ai.evaluation.run_manifest import RunManifestError, load_run_manifest, update_run_manifest
from wsi_ai.privacy import PATIENT_KEY, PrivacyLeakError, assert_public_payload_clean, scan_public_payload
from wsi_ai.features.feature_store import FeatureCacheError
from wsi_ai.runtime.paths import PathConfigError, processed_dir, raw_data_dir, relative_to_repo, splits_dir

import cv_common
from cv_common import (
    EXIT_CONFIG,
    EXIT_INTEGRITY,
    EXIT_MISSING_FEATURES,
    EXIT_OK,
    EXIT_TEST_REFUSED,
    CliError,
    CVInputs,
)

MANIFEST_KIND = cv_common.CV_MANIFEST_KIND
DEFAULT_N_BOOT = 10000
DEFAULT_PROBE_PERMUTATIONS = 200  # D-24: 200 label permutations, seed 1337


# --------------------------------------------------------------------------- writing
def _json_safe(value: Any) -> Any:
    """Non-finite floats become ``None`` so that every file is strict JSON (undefined stays undefined)."""
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(v) for v in value]
    return value


def _drop_timing(value: Any, found: list[float]) -> Any:
    """Remove every ``seconds`` key (wall-clock) from a result and collect the values for stdout."""
    if isinstance(value, dict):
        out = {}
        for key, item in value.items():
            if key == "seconds":
                if isinstance(item, (int, float)):
                    found.append(float(item))
                continue
            out[key] = _drop_timing(item, found)
        return out
    if isinstance(value, list):
        return [_drop_timing(v, found) for v in value]
    return value


def _atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".tmp{os.getpid()}")
    try:
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def _write_json(path: Path, payload: Any) -> None:
    """Registry profile check first (T-07-55), then one atomic, deterministic write."""
    safe = _json_safe(payload)
    try:
        assert_public_payload_clean(safe)
    except PrivacyLeakError as exc:
        raise CliError(
            EXIT_TEST_REFUSED, f"{path.name} would carry an identifier or a path.",
            {"error": "identifier_in_output", "file": path.name, "n_findings": len(exc.findings),
             "message": f"{path.name} would carry an identifier or a path."},
        ) from None
    _atomic_write_text(path, json.dumps(safe, indent=2, sort_keys=True) + "\n")


def _checked_report(text: str) -> str:
    """The report must carry no path, barcode, GDC id, slide_/ext_/feat_ id or patient key (D-03(e))."""
    findings = [f.kind for f in scan_public_payload(text, forbid_internal_ids=True)]
    if PATIENT_KEY.search(text):
        findings.append("PATIENT_KEY")
    if findings:
        raise CliError(
            EXIT_TEST_REFUSED, "REPORT.md would carry an identifier or a path.",
            {"error": "identifier_in_output", "file": "REPORT.md", "n_findings": len(findings),
             "message": "REPORT.md would carry an identifier or a path."},
        )
    return text


# --------------------------------------------------------------------------- inputs
def _load_manifest(run_dir: Path) -> dict[str, Any]:
    try:
        manifest = load_run_manifest(run_dir)
    except RunManifestError as exc:
        raise CliError(EXIT_CONFIG, str(exc)) from None
    if manifest.get("kind") != MANIFEST_KIND:
        raise CliError(EXIT_CONFIG, f"The run directory is not a {MANIFEST_KIND} run (kind {manifest.get('kind')!r}).")
    return manifest


def _check_complete(run_dir: Path, manifest: dict[str, Any]) -> None:
    """Refuse an incomplete run (exit 2) before anything is written: a failed or missing unit, or a failure record."""
    units = manifest.get("units")
    if not isinstance(units, dict) or not isinstance(units.get("completed"), list):
        raise CliError(EXIT_CONFIG, "The run manifest records no units.")
    failed = units.get("failed") or []
    completed = units["completed"]
    total = units.get("total")
    problems: list[str] = []
    if failed:
        problems.append(f"{len(failed)} failed unit(s)")
    if not isinstance(total, int) or len(completed) != total:
        problems.append(f"{len(completed)} of {total} units completed")
    if manifest.get("status") != "completed":
        problems.append(f"manifest status {manifest.get('status')!r}")
    cv_dir = run_dir / "cv"
    n_failure_files = len(list(cv_dir.glob("fold_*_rep_*/failure.json"))) if cv_dir.is_dir() else 0
    if n_failure_files:
        problems.append(f"{n_failure_files} failure record(s)")
    missing = [
        u for u in completed
        if not (cv_dir / f"fold_{u.get('fold')}_rep_{u.get('repeat')}" / "report.json").is_file()
    ]
    if missing:
        problems.append(f"{len(missing)} unit report(s) missing")
    if problems:
        raise CliError(
            EXIT_CONFIG, "The run is incomplete (" + "; ".join(problems) + "); no analysis was written.",
            {"error": "incomplete_run", "problems": problems, "message": "The run is incomplete; nothing was written."},
        )


def _check_recorded(manifest: dict[str, Any], key: str, actual_sha: str) -> None:
    """``run_manifest.inputs.<key>``: the recorded sha, and the file at the recorded path, must both equal ``actual_sha``."""
    record = (manifest.get("inputs") or {}).get(key)
    if not isinstance(record, dict) or not record.get("sha256"):
        raise CliError(EXIT_CONFIG, f"The run manifest records no sha for {key}.")
    if record["sha256"] != actual_sha:
        raise CliError(
            EXIT_INTEGRITY, f"The {key} input differs from the file the run was trained against (sha mismatch).",
            {"error": "integrity", "input": key, "message": f"{key} sha256 differs from run_manifest.inputs"},
        )
    recorded = cv_common.resolve_recorded_path(record.get("path"))
    if recorded.is_file() and cv_common.sha256_file(recorded) != record["sha256"]:
        raise CliError(
            EXIT_INTEGRITY, f"The file recorded for {key} no longer matches its recorded sha.",
            {"error": "integrity", "input": key, "message": f"recorded {key} file differs from its sha"},
        )


def load_run_inputs(run_dir: Path, manifest: dict[str, Any]) -> CVInputs:
    """The run's task, dataset, frozen split and registry, loaded from the config copy and re-verified by sha."""
    config_copy = run_dir / "config.yaml"
    try:
        cfg_bytes = config_copy.read_bytes()
    except OSError:
        raise CliError(EXIT_CONFIG, "The run directory has no config.yaml copy.") from None
    recorded = manifest.get("config") or {}
    if recorded.get("sha256") and cv_common.sha256_file(config_copy) != recorded["sha256"]:
        raise CliError(EXIT_INTEGRITY, "The config copy differs from the sha recorded in the run manifest.")
    cfg = cv_common.load_cv_config(config_copy)
    original = cv_common.resolve_recorded_path(recorded.get("path"))
    inputs = cv_common.load_cv_inputs(cfg, original, cfg_bytes=cfg_bytes)
    _check_recorded(manifest, "cv_split", inputs.split_sha256)
    _check_recorded(manifest, "cohort_extractions", inputs.registry_sha256)
    if manifest.get("honesty_level") != inputs.honesty_level:
        raise CliError(EXIT_INTEGRITY, "The recorded honesty level does not match the config and cohort.")
    return inputs


def _unit_reports(run_dir: Path, manifest: dict[str, Any]) -> list[dict[str, Any]]:
    reports = []
    for unit in manifest["units"]["completed"]:
        path = run_dir / "cv" / f"fold_{unit['fold']}_rep_{unit['repeat']}" / "report.json"
        try:
            reports.append(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            raise CliError(EXIT_CONFIG, "A unit report cannot be read.") from None
    return reports


def _lr_selection(run_dir: Path) -> dict[str, Any] | None:
    """The learning-rate record of an amended protocol (v2 or later) from the run's byte copy of it, else ``None``.

    ``REPORT.md`` of such a run states that the lr was chosen on V0 repeat 0 so its CV score is slightly
    optimistic (D-18). A run without a readable copy, or under the unamended v1, has no such line.
    """
    try:
        protocol = yaml.safe_load((run_dir / "eval_protocol.yaml").read_bytes())
    except (OSError, yaml.YAMLError):
        return None
    if not isinstance(protocol, dict) or not isinstance(protocol.get("protocol_version"), int) or protocol["protocol_version"] < 2:
        return None
    shared = protocol.get("shared_hparams")
    lr = shared.get("learning_rate") if isinstance(shared, dict) else None
    if isinstance(lr, bool) or not isinstance(lr, (int, float)):
        return None
    return {"learning_rate": float(lr), "chosen_lr": float(lr), "pilot_run_id": shared.get("pilot_run_id")}


# --------------------------------------------------------------------------- bias checks (D-23..D-26)
def _acquisition_metadata(args: argparse.Namespace, inputs: CVInputs) -> dict[str, dict[str, Any]]:
    """Acquisition metadata of the DEVELOPMENT slides from the label table and ``slides_qc.csv`` (D-23).

    An explicit ``--qc-csv`` or a real cohort needs a readable table (exit 2). A synthetic cohort without the
    default table gets ``None`` fields with a reason (nothing is inferred from file names).
    """
    explicit = args.qc_csv is not None
    qc_path = (
        cv_common.resolve_arg_path(args.qc_csv) if explicit
        else raw_data_dir() / "tcga_nsclc" / "qc" / "slides_qc.csv"
    )
    if not qc_path.is_file():
        if explicit or inputs.real:
            raise CliError(EXIT_CONFIG, "slides_qc.csv is not readable (pass --qc-csv).")
        qc_path = None
    try:
        metadata = load_acquisition_metadata(inputs.dataset, qc_path)
    except (OSError, UnicodeDecodeError, csv.Error):
        raise CliError(EXIT_CONFIG, "slides_qc.csv is not readable.") from None
    dev = set(inputs.dev_ids)
    return {sid: entry for sid, entry in metadata.items() if sid in dev}  # the held-out slides are never used


def _feature_ids(inputs: CVInputs) -> dict[str, Any]:
    """The pinned ``feature_id`` of every development slide: one id, or one id per encoder (two or more encoders).

    A single-encoder run reads the verified extraction registry. A run whose config lists two or more encoders
    (a Phase 9 dual-path variant) reads the Phase 8 coverage registry instead and returns, per development slide,
    the ids in encoder order (DR-08); no id is hard-coded.
    """
    entries, _ = cv_common.encoder_entries(inputs.cfg.get("features"))
    if len(entries) >= 2:
        return _multi_encoder_feature_ids(inputs, [str(e["encoder_id"]) for e in entries])
    dev = set(inputs.dev_ids)
    pinned = {
        str(entry["slide_id"]): str(entry["feature_id"])
        for entry in inputs.registry.get("slides", [])
        if isinstance(entry, dict) and entry.get("slide_id") in dev and entry.get("feature_id")
    }
    if set(pinned) != dev:
        raise CliError(
            EXIT_MISSING_FEATURES, f"{len(dev - set(pinned))} development slide(s) have no pinned feature id.",
            {"error": "missing_features", "n_missing": len(dev - set(pinned)),
             "message": "development slides without a pinned feature id"},
        )
    return pinned


def _multi_encoder_feature_ids(inputs: CVInputs, encoder_ids: list[str]) -> dict[str, list[str]]:
    """``{slide_id: [feature_id per encoder]}`` for the development slides, from ``cohort_features_v1.json``.

    The registry is verified (schema and sidecar), must have been built against this run's extraction registry
    (exit 3), and every development slide must be ``ok`` on the extraction the run pinned (exit 6). Rows of
    held-out slides are skipped on their ``slide_id`` and never inspected further (T-09-42).
    """
    path = splits_dir() / inputs.task.task_id / COHORT_FEATURES_FILE
    try:
        registry, _ = load_cohort_features(path)
    except FileNotFoundError:
        raise CliError(
            EXIT_CONFIG, "The cohort coverage registry does not exist; run prepare_features.py --verify-only first.",
        ) from None
    except (OSError, ValueError) as exc:
        raise CliError(EXIT_INTEGRITY, f"The cohort coverage registry is not usable: {exc}") from None
    if registry.get("cohort_extractions_sha256") != inputs.registry_sha256:
        raise CliError(EXIT_INTEGRITY, "The coverage registry was built against another extraction registry.")
    slides = registry.get("slides")
    if not isinstance(slides, list):
        raise CliError(EXIT_INTEGRITY, "The cohort coverage registry has no slide rows.")
    dev = set(inputs.dev_ids)
    rows = {entry["slide_id"]: entry for entry in slides if isinstance(entry, dict) and entry.get("slide_id") in dev}
    result: dict[str, list[str]] = {}
    for sid in inputs.dev_ids:
        row = rows.get(sid)
        ids = row.get("feature_ids") if row is not None else None
        if (
            row is None
            or row.get("status") != "ok"
            or row.get("extraction_id") != inputs.pins.get(sid)
            or not isinstance(ids, dict)
            or any(not ids.get(encoder_id) for encoder_id in encoder_ids)
        ):
            n_missing = sum(
                1 for s in inputs.dev_ids
                if rows.get(s) is None or rows[s].get("status") != "ok" or rows[s].get("extraction_id") != inputs.pins.get(s)
            ) or 1
            raise CliError(
                EXIT_MISSING_FEATURES, "A development slide is not ok on every encoder of its pinned extraction.",
                {"error": "missing_features", "n_missing": n_missing,
                 "message": "development slides not ok on their pinned extraction in the coverage registry"},
            )
        result[sid] = [str(ids[encoder_id]) for encoder_id in encoder_ids]
    return result


def compute_bias(
    args: argparse.Namespace,
    inputs: CVInputs,
    oof: list[dict[str, Any]],
    class_names: list[str],
    timings: dict[str, float],
) -> dict[str, Any]:
    """The four DATASET 3.4 bias results; wall-clock values are removed from the JSON and kept in ``timings``."""
    metadata = _acquisition_metadata(args, inputs)
    by_id = inputs.dataset.by_slide_id()
    patient_keys = {sid: inputs.dataset.patient_key(by_id[sid]) for sid in inputs.dev_ids}
    labels = {sid: int(by_id[sid].label_index) for sid in inputs.dev_ids}

    out: dict[str, Any] = {}
    if getattr(args, "skip_probes", False):  # D-31: the probes cost the most and only V0/V4 need them
        out["site_probe"] = out["scanner_probe"] = None
    else:
        t0 = time.monotonic()
        try:
            slide_ids, matrix = mean_pooled_features(processed_dir(), _feature_ids(inputs))
        except FeatureCacheError:
            raise CliError(
                EXIT_MISSING_FEATURES, "A pinned feature cache of a development slide cannot be opened.",
                {"error": "missing_features", "message": "a pinned development feature cache cannot be opened"},
            ) from None
        features = {sid: matrix[i] for i, sid in enumerate(slide_ids)}
        timings["mean_pool_s"] = round(time.monotonic() - t0, 3)

        probe_kw = {"n_permutations": int(args.probe_permutations)}
        for name, fn in (("site_probe", site_probe), ("scanner_probe", scanner_probe)):
            t0 = time.monotonic()
            raw = fn(metadata, features, patient_keys, **probe_kw)
            out[name] = _drop_timing(raw, [])
            timings[f"{name}_s"] = round(time.monotonic() - t0, 3)
        out["site_probe"]["n_sites"] = out["site_probe"]["n_levels"]

    # a split frozen with purpose sensitivity (patient-grouped, 09-13) is not site-preserved by design: its
    # site-only baseline is reported (site_preserved_required false); every other split keeps the leak refusal
    split_extra = inputs.split_mapping.get("extra")
    site_preserved = not (isinstance(split_extra, dict) and split_extra.get("purpose") == cv_common.SENSITIVITY_PURPOSE)
    try:
        baselines = confounder_baselines(inputs.split.folds, metadata, labels, require_site_preserved=site_preserved)
    except ValueError:
        raise CliError(
            EXIT_INTEGRITY, "A site-only baseline is not 0.5 in a site-preserved fold (a site leak).",
            {"error": "integrity", "message": "site baseline is not 0.5 in a site-preserved fold"},
        ) from None
    out["confounder_baselines"] = baselines
    # the OOF rows carry probabilities as {class: p}; the strata read them as a list in class order
    rows = [{**r, "probabilities": [r["probabilities"][c] for c in class_names]} for r in oof]
    strata = stratified_metrics(rows, metadata)
    for stratum, block in strata.items():  # class counts per level: the tables of a shortcut review (D-22)
        counts: dict[str, dict[str, int]] = {}
        for sid in inputs.dev_ids:
            value = metadata[sid].get(stratum)
            level = MISSING_LEVEL if value is None else str(value)
            per_class = counts.setdefault(level, {name: 0 for name in class_names})
            per_class[class_names[labels[sid]]] += 1
        block["class_counts"] = counts
    out["strata"] = strata
    out["flags"] = list(baselines["flags"])
    return out


# --------------------------------------------------------------------------- run
def _run(args: argparse.Namespace) -> int:
    started = time.monotonic()
    timings: dict[str, float] = {}
    run_dir = cv_common.resolve_run_ref(args.run)  # a run id or a path inside the runs dir, else exit 2
    manifest = _load_manifest(run_dir)
    _check_complete(run_dir, manifest)
    inputs = load_run_inputs(run_dir, manifest)
    honesty = inputs.honesty_level
    class_names = list(inputs.task.class_names)

    oof_path = run_dir / "cv" / "oof_predictions.jsonl"
    if not oof_path.is_file():
        raise CliError(EXIT_CONFIG, "The run has no cv/oof_predictions.jsonl.")
    try:
        oof = load_oof(oof_path, dev_slide_ids=inputs.dev_ids)
    except ValueError as exc:
        raise CliError(EXIT_INTEGRITY, f"The out-of-fold predictions are not usable: {exc}") from None

    label = MODEL_SELECTION_LABEL if honesty == "TRAINED-ON-REAL" else SYNTHETIC_BANNER
    t0 = time.monotonic()
    summary = summarize_cv(
        oof,
        class_names=class_names,
        ratio=cv_test_train_ratio(inputs.split),
        label=label,
        variant=str(inputs.cfg["variant"]),
        unit_reports=_unit_reports(run_dir, manifest),
        test_access_count=int(manifest.get("test_access_count", 0)),
        n_boot=int(args.n_boot),
    )
    timings["summary_s"] = round(time.monotonic() - t0, 3)
    try:
        temperature, reliability = fit_and_crossfit_temperature(oof)
    except ValueError as exc:
        raise CliError(EXIT_CONFIG, f"The temperature cannot be fitted: {exc}") from None

    skip_probes = bool(getattr(args, "skip_probes", False))
    bias = compute_bias(args, inputs, oof, class_names, timings)  # everything is computed before anything is written

    written: list[Path] = []
    for path, payload in (
        (run_dir / "cv" / "summary.json", summary),
        (run_dir / "calibration" / "temperature.json", temperature),
        (run_dir / "calibration" / "oof_reliability.json", reliability),
        (run_dir / "bias" / "site_probe.json", bias["site_probe"]),
        (run_dir / "bias" / "scanner_probe.json", bias["scanner_probe"]),
        (run_dir / "bias" / "confounder_baselines.json", bias["confounder_baselines"]),
        (run_dir / "bias" / "strata.json", bias["strata"]),
    ):
        if payload is None:  # a skipped probe: no file, and no stale file of an earlier analysis (T-09-43)
            path.unlink(missing_ok=True)
            continue
        _write_json(path, payload)
        written.append(path)

    analysis = {  # recorded in the manifest so that the report can state the sizes the analysis used
        "n_boot": int(args.n_boot),
        "bootstrap_seed": 1337,
        "probe_permutations": int(args.probe_permutations),
    }
    if skip_probes:  # only a skip is recorded; a full analysis keeps the Phase 7 block byte-identical
        analysis["probes"] = "skipped"
    report = _checked_report(
        render_report_md(
            summary, temperature, bias, {**manifest, "analysis": analysis}, honesty_level=honesty,
            lr_selection=_lr_selection(run_dir),
        )
    )
    report_path = run_dir / "REPORT.md"
    _atomic_write_text(report_path, report)
    written.append(report_path)
    if args.summary_md is not None:
        target = cv_common.resolve_arg_path(args.summary_md)
        target.parent.mkdir(parents=True, exist_ok=True)
        _atomic_write_text(target, report)

    scan = scan_run_dir(
        run_dir, test_slide_ids=inputs.test_ids, test_patient_keys=inputs.test_patient_keys, check_test_ids=True
    )
    update_run_manifest(run_dir, test_ids_absent=bool(scan["clean"]), analysis=analysis)
    if not scan["clean"]:
        message = "The run directory holds test ids or TCGA identifiers."
        raise CliError(
            EXIT_TEST_REFUSED, message,
            {"error": "test_ids_in_run_dir", "n_test_id_hits": len(scan["test_id_hits"]),
             "n_identifier_hits": len(scan["identifier_hits"]), "message": message},
        )
    timings["total_s"] = round(time.monotonic() - started, 3)
    print(json.dumps({
        "run_id": manifest.get("run_id"),
        "run_dir": relative_to_repo(run_dir),
        "honesty_level": honesty,
        "files": sorted(p.relative_to(run_dir).as_posix() for p in written),
        "test_ids_absent": True,
        "timings_s": timings,
    }, indent=2))
    return EXIT_OK


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run", required=True, help="run id or run directory of a completed CV run")
    ap.add_argument("--qc-csv", default=None, type=Path, help="slides_qc.csv with the acquisition columns")
    ap.add_argument("--summary-md", default=None, type=Path, help="also write REPORT.md to this path")
    ap.add_argument(
        "--skip-probes", action="store_true",
        help="do not compute the site and scanner probes (strata and confounder baselines are still written)",
    )
    # speed-ups for synthetic tests; the defaults are the pre-registered values (D-20, D-24) and the chosen
    # values are recorded inside the JSON (n_boot of the bootstrap, n_permutations of the probes)
    ap.add_argument("--n-boot", default=DEFAULT_N_BOOT, type=int, help=argparse.SUPPRESS)
    ap.add_argument("--probe-permutations", default=DEFAULT_PROBE_PERMUTATIONS, type=int, help=argparse.SUPPRESS)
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
