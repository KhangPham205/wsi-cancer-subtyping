#!/usr/bin/env python3
"""Refit a signed Phase 19 baseline from its complete development-only CV output."""

from __future__ import annotations

import argparse
import dataclasses
import hashlib
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import run_context_cv as cv


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path: Path, value: dict) -> None:
    from wsi_ai.privacy import assert_committed_json_clean

    assert_committed_json_clean(value)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=1, sort_keys=True) + "\n", encoding="utf-8")


def validate_cv_output(cv_dir: Path, *, variant: str, expected: dict,
                       repeats: int = 3, folds: int = 5) -> dict:
    """Check the CV-output half of the refit against the frozen pins and return validated values.

    Reads ``run_config.json``/``summary.json`` plus every ``r{repeat}f{fold}`` unit's
    ``report.json``/``oof.json``: the config must match every frozen pin, the summary must
    report a complete run (``repeats * folds`` units, zero test accesses, the same variant
    and protocol), each unit's report/OOF rows must agree with their directory, and the OOF
    rows must cover the same development slides in every repeat with no duplicates.
    Returns ``{"best_epochs": [...], "rows": [...], "n_units": ...}``.
    """
    config = json.loads((cv_dir / "run_config.json").read_text(encoding="utf-8"))
    summary = json.loads((cv_dir / "summary.json").read_text(encoding="utf-8"))
    n_units = repeats * folds
    if any(config.get(key) != value for key, value in expected.items()):
        raise ValueError("CV run configuration does not match the frozen refit inputs")
    if (summary.get("n_units_completed") != n_units or summary.get("n_units_expected") != n_units
            or summary.get("test_access_count") != 0 or summary.get("variant") != variant
            or summary.get("protocol_sha256") != expected["protocol_sha256"]):
        raise ValueError("CV summary is incomplete or disagrees with the signed protocol")
    best_epochs: list[int] = []
    rows: list[dict] = []
    for repeat in range(repeats):
        for fold in range(folds):
            unit = cv_dir / f"r{repeat}f{fold}"
            report = json.loads((unit / "report.json").read_text(encoding="utf-8"))
            oof = json.loads((unit / "oof.json").read_text(encoding="utf-8"))
            if report["unit"]["repeat"] != repeat or report["unit"]["fold"] != fold:
                raise ValueError("CV fold report does not match its directory")
            if any(row["repeat"] != repeat or row["fold"] != fold for row in oof):
                raise ValueError("CV OOF rows do not match their fold")
            best_epochs.append(int(report["best_epoch"]))
            rows.extend(oof)
    per_repeat = [{row["slide_id"] for row in rows if row["repeat"] == r} for r in range(repeats)]
    if (not rows or not per_repeat[0]
            or any(slides != per_repeat[0] for slides in per_repeat)
            or len(rows) != repeats * len(per_repeat[0])):
        raise ValueError("CV OOF rows must cover the same development slides in each repeat")
    return {"best_epochs": best_epochs, "rows": rows, "n_units": n_units}


def check_refit_model_matches_cv(run_config: dict, cv_config: dict) -> None:
    """The refit must build exactly the model the CV run trained (architecture and full model config,
    including a Mamba ``scan_backend``): a refit recorded with another config is a different run."""
    for key in ("architecture", "model"):
        if run_config.get(key) != cv_config.get(key):
            raise ValueError(f"refit {key} differs from the CV run's recorded {key}: "
                             f"{run_config.get(key)!r} != {cv_config.get(key)!r}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--variant", choices=("M1", "P1", "P1-cls"), required=True)
    for name in ("pins-dir", "split", "extraction-map", "processed-dir", "cache-manifest",
                 "protocol", "binding", "cv-dir", "out-dir"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    parser.add_argument("--device", default="cuda")
    parser.add_argument("--scan-backend", choices=cv.SCAN_BACKENDS, default="auto",
                        help="Mamba only: must equal the CV run's recorded scan backend (M1 CV used 'kernel')")
    parser.add_argument("--model-id", default=None,
                        help="registry model id of the refit checkpoint (default refit_<variant>)")
    args = parser.parse_args()
    for name in ("pins_dir", "split", "extraction_map", "processed_dir", "cache_manifest",
                 "protocol", "binding", "cv_dir", "out_dir"):
        if not getattr(args, name).is_absolute():
            parser.error(f"--{name.replace('_', '-')} must be an absolute path")

    from wsi_ai.evaluation.cv_analysis import fit_and_crossfit_temperature
    from wsi_ai.evaluation.refit_rule import canonical_refit_block, evaluate_refit_guard, refit_epochs
    from wsi_ai.runtime.gpu_session import gpu_session
    from wsi_ai.training.runner import run_refit

    inputs = cv.load_inputs(args.pins_dir, args.split, args.extraction_map)
    binding = json.loads(args.binding.read_text(encoding="utf-8"))
    lr = float(binding["selected_learning_rate"])
    _, protocol_sha = cv.load_phase19_protocol(
        args.protocol, inputs, cache_manifest=args.cache_manifest, variant=args.variant, lr=lr,
    )
    _, binding_sha = cv._verify_binding(
        args.binding, protocol_sha=protocol_sha, inputs=inputs,
        cache_manifest=args.cache_manifest, variant=args.variant, lr=lr,
    )
    config_path = args.cv_dir / "run_config.json"
    summary_path = args.cv_dir / "summary.json"
    expected = {
        "variant": args.variant, "learning_rate": lr, "protocol_sha256": protocol_sha,
        "split_sha256": inputs["split_sha256"], "cache_manifest_sha256": sha(args.cache_manifest),
        "run_binding_sha256": binding_sha, "training_defaults_sha256": sha(cv.DEFAULTS),
        "protocol_status": "signed",
    }
    validated = validate_cv_output(args.cv_dir, variant=args.variant, expected=expected)
    best_epochs, rows = validated["best_epochs"], validated["rows"]
    epoch_count = refit_epochs(best_epochs)
    temperature, reliability = fit_and_crossfit_temperature(rows)
    calibration = {
        "method": "temperature", "temperature": temperature["temperature"],
        "fitted_on": "pooled_oof_logits", "transfer_note": temperature["transfer_note"],
    }
    rule = canonical_refit_block()
    refit = inputs["split"]["refit"]
    train, inner = tuple(refit["train_slide_ids"]), tuple(refit["inner_val_slide_ids"])
    dev = {sample.slide_id for sample in inputs["dataset"].samples}
    if set(train) & set(inner) or set(train) | set(inner) != dev:
        raise ValueError("Refit train and inner-validation sets must partition the proven development cohort")

    run_args = SimpleNamespace(
        variant=args.variant, lr=lr, device=args.device, encoder_id="phikon_v2",
        processed_dir=args.processed_dir,
        protocol=args.protocol, cache_manifest=args.cache_manifest,
        allow_unsigned_deviation=False, run_binding_sha256=binding_sha,
        scan_backend=args.scan_backend,
    )
    ctx, run_config, config_sha = cv._context(inputs, run_args)
    cv_config = json.loads(config_path.read_text(encoding="utf-8"))
    check_refit_model_matches_cv(run_config, cv_config)
    ctx = dataclasses.replace(ctx, processed_dir=args.processed_dir)
    split = SimpleNamespace(refit=SimpleNamespace(train=train, inner_val=inner))
    source = {
        "schema": "phase19-refit-source/1", "variant": args.variant,
        "cv_config_sha256": sha(config_path), "cv_summary_sha256": sha(summary_path),
        "best_epochs": best_epochs, "selected_epochs": epoch_count,
        "protocol_sha256": protocol_sha, "binding_sha256": binding_sha,
        "split_sha256": inputs["split_sha256"], "cache_manifest_sha256": sha(args.cache_manifest),
    }
    write_json(args.out_dir / "refit_source.json", source)
    write_json(args.out_dir / "calibration.json", {"schema": "phase19-calibration/1", **temperature,
                                                     "reliability": reliability, "source": source})

    with gpu_session(device=args.device, mode="auto", holder_kind="cli", holder_id=f"phase19-refit:{os.getpid()}",
                     purpose="refit", wait_s=60.0, min_free_bytes=2 * 1024**3) as session:
        ctx = dataclasses.replace(ctx, lease=session.lease)
        output = run_refit(
            ctx, split, model_id=args.model_id or f"refit_{args.variant.lower().replace('-', '_')}", learning_rate=lr,
            seed=int(refit["seed"]), calibration=calibration, out_dir=args.out_dir,
            training_cv={"n_units": 15, "cv_split_sha256": inputs["split_sha256"],
                         "config_sha256": config_sha, "source_sha256": sha(config_path)},
            refit_rule=rule, refit_epochs=epoch_count, epochs_source=source,
            log=lambda message: None,
        )
    guard = evaluate_refit_guard(output.metrics["train"], output.metrics["inner_val"],
                                 rule["guard"], num_classes=inputs["task"].num_classes)
    record = {
        "schema": "phase19-refit-result/1", "variant": args.variant,
        "status": "completed" if guard["passed"] else "refused_uninformative",
        "epochs": epoch_count, "learning_rate": lr, "temperature": temperature["temperature"],
        "guard": guard, "source_sha256": sha(args.out_dir / "refit_source.json"),
        "calibration_sha256": sha(args.out_dir / "calibration.json"),
        "checkpoint_sha256": sha(output.checkpoint_dir / "checkpoint.json"),
        "weights_sha256": sha(output.checkpoint_dir / "model_weights.pt"),
    }
    write_json(args.out_dir / "refit_result.json", record)
    print(json.dumps(record, sort_keys=True))
    return 0 if guard["passed"] else 9


if __name__ == "__main__":
    sys.exit(main())
