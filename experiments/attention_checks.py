"""Development-split attention sanity checks (XAI-06; 10 D-47..D-49, R-25..R-28, R-49).

Runs the Phase 10 library (``wsi_ai.evaluation.attention_checks`` numerics and
``wsi_ai.inference.attention_probes`` torch probes) over registered inferences and writes one run directory::

    python experiments/attention_checks.py --model-id ID --inference-id inf_... [--inference-id inf_...]
        [--checks randomization,deletion,stability] [--fold-checkpoint DIR ...] [--label-csv PATH]
        [--split dev] [--device cpu|cuda] [--gpu-lease on|off] [--allow-synthetic] [--out-root DIR]

Checks (all through the library, no numerics here): cumulative model randomisation (Spearman rho between the
original and the re-initialised attention), top-attention deletion against random deletion in the predicted
class's raw softmax probability, and fold stability (pairwise Spearman rho between the attention of two or
more ``--fold-checkpoint`` models on the same bag). Every number is an association between attention and the
model output; attention is not explanation (Jain & Wallace 2019) and this is not a localisation claim.

Development data only. ``--split`` accepts exactly ``dev``: the value ``test`` is refused with exit 4 and any
other value with exit 2, both during argument validation and before a model, label, feature or result file
is opened. ``dev`` means the label CSV puts the slide's patient in ``train`` or ``val``; a slide whose split is
test, blank or missing exits 4 before any bag is loaded and no run directory is created. This CLI has no
unlock option and uses no grant machinery, so it can neither create, extend nor count a held-out access.

``--label-csv`` is required unless every model of the run (the registered model and every ``--fold-checkpoint``)
is a synthetic test fixture, so the split proof always runs before a trained model touches a bag. A run that mixes
synthetic and trained models exits 2: neither SYNTHETIC-TESTED nor TRAINED-ON-REAL would be true for it. Every
accepted run therefore carries one provenance, and its honesty label is that provenance's level.

Paths: defaults come from ``wsi_ai.runtime.paths``; a relative flag value resolves against the repository root,
never the working directory; ``--out-root`` must lie inside the experiments runs directory. The summary JSON on
stdout carries absolute resolved paths; nothing written to disk does.

Outputs, written under ``<out root>/<YYYYMMDD-HHMM>_attention_checks_<sha8>/`` (the run id kind is
``attention_checks`` because the Phase 5 writer only accepts ``[a-z0-9_]``): ``run_manifest.json`` and, last
and atomically, ``attention_checks.json`` (schema ``attention-checks/1``). Per-slide rows carry only
``patient_key`` and ``inference_id``. A run directory is never overwritten.

Exit codes (R-41 / 07 D-05): 0 ok, 2 usage / config, 3 integrity (inference, model or feature disagreement, an
existing run directory, an identifier in the output), 4 test access refused, 5 gpu_busy, 6 missing or
misaligned features. Results are deterministic for a fixed seed (1337) on CPU.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import sys
from pathlib import Path
from typing import Any

from wsi_ai.evaluation import attention_checks as library
from wsi_ai.evaluation.run_manifest import (
    RunManifestError,
    honesty_level_for,
    make_run_id,
    write_run_manifest,
)
from wsi_ai.features.feature_store import FeatureCacheError, features_root, open_feature_cache
from wsi_ai.inference.results import (
    INFERENCE_DIRNAME,
    INFERENCE_ID_PATTERN,
    load_inference_result,
)
from wsi_ai.models.checkpoint import (
    PROVENANCE_SYNTHETIC,
    CheckpointError,
    check_features_compatibility,
    load_checkpoint,
    read_contract,
)
from wsi_ai.privacy import scan_public_payload
from wsi_ai.runtime.gpu_lease import GpuBusyError, GpuLeaseConfigError
from wsi_ai.runtime.gpu_session import GPU_BUSY_EXIT_CODE, gpu_session, validate_lease_mode
from wsi_ai.runtime.paths import (
    PathConfigError,
    PathLeakError,
    assert_run_dir_allowed,
    experiments_runs_dir,
    models_dir as default_models_dir,
    processed_dir as default_processed_dir,
    repo_root,
)
from wsi_ai.tasks.labels import LabelValidationError, load_labeled_dataset, patient_key
from wsi_ai.tasks.task_config import TaskConfig, TaskConfigError

ATTENTION_CHECKS_SCHEMA = "attention-checks/1"
RUN_KIND = "attention_checks"
DEV_SPLITS = ("train", "val")
ALL_CHECKS = ("randomization", "deletion", "stability")
SEED = 1337
DELETION_QS = (1, 5, 10, 20)
DELETION_N_RANDOM = 20
DELETION_BOOTSTRAP = 2000

EXIT_OK = 0
EXIT_CONFIG = 2
EXIT_INTEGRITY = 3
EXIT_TEST_ACCESS_REFUSED = 4
EXIT_GPU_BUSY = GPU_BUSY_EXIT_CODE  # 5
EXIT_FEATURES = 6

_PLACEHOLDER_RUN = "_placeholder"


class CliError(Exception):
    """A tabled failure: one JSON object on stderr and ``code`` as the exit status."""

    def __init__(self, code: int, error: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.error = error


# --------------------------------------------------------------------------- helpers
def _resolve(value: Path | str) -> Path:
    path = Path(value)
    return (path if path.is_absolute() else repo_root() / path).resolve()


def _json_safe(value: Any) -> Any:
    """Non-finite floats become ``None`` so the file is strict JSON (undefined stays undefined)."""
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(v) for v in value]
    return value


def _atomic_write_text(path: Path, text: str) -> None:
    tmp = path.with_name(path.name + f".tmp{os.getpid()}")
    try:
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def _parse_checks(text: str) -> list[str]:
    checks = [c.strip() for c in text.split(",") if c.strip()]
    if not checks:
        raise CliError(EXIT_CONFIG, "config", "--checks must name at least one check.")
    unknown = sorted(set(checks) - set(ALL_CHECKS))
    if unknown:
        raise CliError(EXIT_CONFIG, "config", f"unknown check(s) {unknown}; expected a subset of {list(ALL_CHECKS)}.")
    return [c for c in ALL_CHECKS if c in checks]


def _inference_ids(args: argparse.Namespace) -> list[str]:
    ids: list[str] = list(args.inference_id or [])
    if args.inference_list is not None:
        path = _resolve(args.inference_list)
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            raise CliError(EXIT_CONFIG, "config", "--inference-list cannot be read.") from None
        for line in text.splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                ids.append(line)
    if not ids:
        raise CliError(EXIT_CONFIG, "config", "pass --inference-id (repeatable) or --inference-list.")
    for inference_id in ids:
        if not INFERENCE_ID_PATTERN.fullmatch(inference_id):
            raise CliError(EXIT_CONFIG, "config", f"an inference id must match {INFERENCE_ID_PATTERN.pattern}.")
    if len(set(ids)) != len(ids):
        raise CliError(EXIT_CONFIG, "config", "an inference id was given more than once.")
    return ids


def _find_inference(processed: Path, inference_id: str) -> tuple[str, dict[str, Any]]:
    """The (slide dir name, result) of one inference; the scan joins only names it listed itself."""
    matches: list[str] = []
    if processed.is_dir():
        matches = sorted(
            child.name for child in processed.iterdir() if (child / INFERENCE_DIRNAME / inference_id).is_dir()
        )
    if len(matches) != 1:
        raise CliError(EXIT_INTEGRITY, "inference_not_found" if not matches else "inference_ambiguous",
                       "an inference id does not resolve to exactly one stored result.")
    result = load_inference_result(processed, matches[0], inference_id)
    if result is None:
        raise CliError(EXIT_INTEGRITY, "inference_unreadable", "a stored inference result is missing or incomplete.")
    return matches[0], result


def _load_labels(label_csv: Path, contract: Any):
    try:
        return load_labeled_dataset(label_csv, TaskConfig.from_dict(contract.task))
    except (OSError, LabelValidationError, TaskConfigError, ValueError):
        raise CliError(EXIT_CONFIG, "config", "the label CSV cannot be read or is invalid for the model's task.") from None


def _group_keys(contract: Any, slides: list[str], dataset: Any | None) -> list[str]:
    """Patient key per slide: from the label CSV, or the slide itself for a synthetic run without labels."""
    task_id = contract.task["task_id"]
    if dataset is None:
        return [patient_key(task_id, slide_id) for slide_id in slides]
    by_slide = dataset.by_slide_id()
    keys = []
    for slide_id in slides:
        sample = by_slide.get(slide_id)
        if sample is None:
            raise CliError(EXIT_CONFIG, "config", "a slide of the inference list is not in the label CSV.")
        keys.append(patient_key(task_id, dataset.patient_group_id(sample)))
    return keys


# --------------------------------------------------------------------------- computation
def _bag_for(processed: Path, slide_id: str, result: dict[str, Any], contract: Any):
    """One concatenated bag [N, D] in contract order after the compatibility check (exit 6 on any problem)."""
    ids = result.get("feature_cache_ids") or ([result["feature_cache_id"]] if result.get("feature_cache_id") else [])
    if not ids:
        raise CliError(EXIT_FEATURES, "features_missing", "an inference result names no feature cache.")
    import numpy as np

    entries = []
    for feature_id in ids:
        directory = features_root(processed, slide_id) / str(feature_id)
        try:
            entries.append(open_feature_cache(directory))
        except (FeatureCacheError, OSError, KeyError, TypeError, ValueError):
            raise CliError(EXIT_FEATURES, "features_missing", "a feature cache is missing or invalid.") from None
    problems = check_features_compatibility(contract, [entry.manifest for entry in entries])
    if problems:
        raise CliError(EXIT_FEATURES, "features_incompatible",
                       f"the feature caches do not fit the model ({len(problems)} problem(s)).")
    arrays = [entry.load_embeddings() for entry in entries]
    if len({int(a.shape[0]) for a in arrays}) != 1:
        raise CliError(EXIT_FEATURES, "features_misaligned", "the feature parts have different row counts.")
    return arrays[0] if len(arrays) == 1 else np.concatenate(arrays, axis=1)


def _compute(
    *,
    checks: list[str],
    model: Any,
    folds: list[Any],
    device: str,
    slides: list[str],
    results: list[dict[str, Any]],
    keys: list[str],
    inference_ids: list[str],
    processed: Path,
    contract: Any,
) -> dict[str, Any]:
    import numpy as np
    import torch
    from wsi_ai.inference import attention_probes as probes

    rand_rows: list[dict[str, Any]] = []
    deletion_records: list[Any] = []
    deletion_slides: list[dict[str, Any]] = []
    stability_rows: list[dict[str, Any]] = []
    for slide_id, result, key, inference_id in zip(slides, results, keys, inference_ids, strict=True):
        bag_np = _bag_for(processed, slide_id, result, contract)
        bag = torch.from_numpy(np.ascontiguousarray(bag_np, dtype=np.float32)).to(device)
        attention = probes.attention_for_bag(model, bag, None)
        if "randomization" in checks:
            for stage in library.CASCADE_STAGES:
                try:
                    randomised = probes.randomize_cascade(model, stage, SEED)
                except AttributeError:
                    raise CliError(EXIT_CONFIG, "config", "the model architecture has no cascade stage to randomise.") from None
                rho, reason = library.spearman(attention, probes.attention_for_bag(randomised, bag, None))
                rand_rows.append({"patient_key": key, "inference_id": inference_id, "stage": stage,
                                  "rho": rho, "reason": reason})
        if "deletion" in checks:
            with torch.inference_mode():
                target = int(torch.argmax(model(bag).logits))
            record = probes.deletion_probe(model, bag, attention, target, DELETION_QS, DELETION_N_RANDOM, SEED)
            deletion_records.append(record)
            deletion_slides.append({
                "patient_key": key, "inference_id": inference_id, "base_prob": record.base_prob,
                "n_patches": record.n_patches,
                "drop_top": list(record.drop_top), "drop_random": list(record.drop_random),
            })
        if "stability" in checks:
            by_model = {f"fold_{k}": probes.attention_for_bag(fold, bag, None) for k, fold in enumerate(folds)}
            stability_rows.append({"patient_key": key, "inference_id": inference_id,
                                   "stability": library.stability(by_model)})
    return {
        "randomization": library.summarize_randomization(rand_rows) if "randomization" in checks else None,
        "deletion": (
            {**library.summarize_deletion(deletion_records, DELETION_QS, groups=keys,
                                          B=DELETION_BOOTSTRAP, seed=SEED),
             "n_random": DELETION_N_RANDOM, "per_slide": deletion_slides}
            if "deletion" in checks else None
        ),
        "stability": library.summarize_stability(stability_rows) if "stability" in checks else None,
    }


# --------------------------------------------------------------------------- run
def _refuse_non_dev_split(split: str) -> None:
    """Argument validation only: no model, label, feature or result file has been opened when this runs."""
    if str(split).strip().lower() == "test":
        raise CliError(EXIT_TEST_ACCESS_REFUSED, "test_access_refused",
                       "this CLI runs on the development split only; held-out data is never read here.")
    if split != "dev":
        raise CliError(EXIT_CONFIG, "config", "--split accepts only 'dev'.")


def _require_dev_slides(dataset: Any, slides: list[str]) -> None:
    """Exit 4 unless every slide's patient is in train or val (blank, absent or test: refused, fail-closed)."""
    by_slide = dataset.by_slide_id()
    test_patients = {dataset.patient_group_id(s) for s in dataset.samples if s.split == "test"}
    refused = 0
    for slide_id in slides:
        sample = by_slide.get(slide_id)
        if sample is None or sample.split not in DEV_SPLITS or dataset.patient_group_id(sample) in test_patients:
            refused += 1
    if refused:
        raise CliError(EXIT_TEST_ACCESS_REFUSED, "test_access_refused",
                       f"{refused} slide(s) are not in the development split of the label CSV; nothing was loaded.")


def _run(args: argparse.Namespace) -> int:
    _refuse_non_dev_split(args.split)
    try:
        validate_lease_mode(args.gpu_lease, args.device)  # before any file or CUDA call (R-26)
    except GpuLeaseConfigError as exc:
        raise CliError(EXIT_CONFIG, "config", str(exc)) from None
    checks = _parse_checks(args.checks)
    try:
        runs = experiments_runs_dir()
        models = _resolve(args.models_dir) if args.models_dir is not None else default_models_dir().resolve()
        processed = _resolve(args.processed_dir) if args.processed_dir is not None else default_processed_dir().resolve()
        out_root = _resolve(args.out_root) if args.out_root is not None else runs.resolve()
        assert_run_dir_allowed(out_root / _PLACEHOLDER_RUN)
    except PathConfigError as exc:
        raise CliError(EXIT_CONFIG, "config", str(exc)) from None
    if not args.model_id or Path(args.model_id).name != args.model_id:
        raise CliError(EXIT_CONFIG, "config", "--model-id must be a single registry directory name.")
    if "stability" in checks and len(args.fold_checkpoint or []) < 2:
        raise CliError(EXIT_CONFIG, "config", "the stability check needs at least two --fold-checkpoint models.")

    try:
        contract = read_contract(models / args.model_id)
    except CheckpointError as exc:
        raise CliError(EXIT_CONFIG, "config", str(exc)) from None
    fold_dirs = [_resolve(p) for p in (args.fold_checkpoint or [])]
    try:
        fold_contracts = [read_contract(p) for p in fold_dirs]
    except CheckpointError as exc:
        raise CliError(EXIT_CONFIG, "config", str(exc)) from None
    provenances = {contract.provenance, *(c.provenance for c in fold_contracts)}
    if PROVENANCE_SYNTHETIC in provenances and not args.allow_synthetic:
        raise CliError(EXIT_CONFIG, "config", "a synthetic-provenance model needs --allow-synthetic.")
    for fold in fold_contracts:
        if fold.encoders != contract.encoders or fold.label_mapping != contract.label_mapping:
            raise CliError(EXIT_INTEGRITY, "fold_mismatch", "a fold checkpoint does not match the model's task or encoders.")

    if len(provenances) > 1:
        raise CliError(EXIT_CONFIG, "config",
                       "every model of a run must share one provenance (all synthetic test fixtures or all trained models).")
    # every model counts, not only the registered one: a trained fold must never read an unproven slide (CR-AI-01)
    if args.label_csv is None and provenances != {PROVENANCE_SYNTHETIC}:
        raise CliError(EXIT_CONFIG, "config", "a trained model needs --label-csv to prove the development split.")

    ids = _inference_ids(args)
    slides: list[str] = []
    results: list[dict[str, Any]] = []
    for inference_id in ids:
        slide_id, result = _find_inference(processed, inference_id)
        if result.get("model_id") != contract.model_id:
            raise CliError(EXIT_INTEGRITY, "model_mismatch", "an inference was produced by a different model.")
        slides.append(slide_id)
        results.append(result)

    dataset = _load_labels(_resolve(args.label_csv), contract) if args.label_csv is not None else None
    if dataset is not None:
        _require_dev_slides(dataset, slides)
    split_check = "label_csv" if dataset is not None else "not_performed"
    keys = _group_keys(contract, slides, dataset)

    (provenance,) = provenances  # exactly one: mixed runs were refused above
    try:
        honesty = honesty_level_for(provenance)
    except RunManifestError as exc:
        raise CliError(EXIT_INTEGRITY, "provenance", str(exc)) from None
    config_sha = hashlib.sha256(json.dumps({
        "model_id": contract.model_id, "weights_sha256": contract.weights_sha256, "inference_ids": ids,
        "checks": checks, "folds": [c.weights_sha256 for c in fold_contracts], "split": "dev",
        "label_csv": str(_resolve(args.label_csv)) if args.label_csv is not None else None,
        "device": args.device, "out_root": str(out_root), "seed": SEED,
    }, sort_keys=True).encode("utf-8")).hexdigest()
    run_id = make_run_id(RUN_KIND, config_sha)
    try:
        run_dir = assert_run_dir_allowed(out_root / run_id)
    except PathConfigError as exc:
        raise CliError(EXIT_CONFIG, "config", str(exc)) from None
    if run_dir.exists():
        raise CliError(EXIT_INTEGRITY, "run_exists", "the run directory already exists; it is never overwritten.")

    with gpu_session(device=args.device, mode=args.gpu_lease, holder_kind="cli", holder_id=run_id,
                     purpose="attention_checks") as session:
        try:
            _, model = load_checkpoint(models / args.model_id, device=args.device, allow_synthetic=args.allow_synthetic)
            folds = [load_checkpoint(p, device=args.device, allow_synthetic=args.allow_synthetic)[1] for p in fold_dirs]
        except CheckpointError as exc:
            raise CliError(EXIT_INTEGRITY, "checkpoint", str(exc)) from None
        computed = _compute(
            checks=checks, model=model, folds=folds, device=args.device, slides=slides, results=results,
            keys=keys, inference_ids=ids, processed=processed, contract=contract,
        )
        lease = session.summary()

    payload = _json_safe({
        "schema": ATTENTION_CHECKS_SCHEMA,
        "honesty_level": honesty,
        "model_id": contract.model_id,
        "n_slides": len(slides),
        "split": "dev",
        "split_check": split_check,
        "checks": checks,
        **computed,
        "caveat": library.CAVEAT,
    })
    if scan_public_payload(payload):  # nothing is written when an identifier or path would leak (R-28)
        raise CliError(EXIT_INTEGRITY, "identifier_in_output", "the result would carry an identifier or a path.")
    try:
        run_dir.mkdir(parents=True, exist_ok=False)
    except FileExistsError:
        raise CliError(EXIT_INTEGRITY, "run_exists", "the run directory already exists; it is never overwritten.") from None
    try:
        write_run_manifest(
            run_dir, run_id=run_id, kind=RUN_KIND, honesty_level=honesty, config_sha256=config_sha,
            data={"n_slides": len(slides), "n_patients": len(set(keys)), "split": "dev", "split_check": split_check},
            split={"name": "dev", "check": split_check},
            models=[{"model_id": contract.model_id, "weights_sha256": contract.weights_sha256,
                     "provenance": contract.provenance}]
            + [{"role": f"fold_{k}", "model_id": c.model_id, "weights_sha256": c.weights_sha256,
                "provenance": c.provenance} for k, c in enumerate(fold_contracts)],
            seeds={"seed": SEED, "deletion_n_random": DELETION_N_RANDOM, "bootstrap_B": DELETION_BOOTSTRAP},
            gpu_lease=lease,
        )
    except (RunManifestError, PathLeakError) as exc:
        raise CliError(EXIT_INTEGRITY, "manifest", str(exc)) from None
    _atomic_write_text(run_dir / "attention_checks.json", json.dumps(payload, indent=2, sort_keys=True) + "\n")

    print(json.dumps({
        "run_id": run_id,
        "run_dir": str(run_dir),
        "attention_checks": str(run_dir / "attention_checks.json"),
        "run_manifest": str(run_dir / "run_manifest.json"),
        "models_dir": str(models),
        "processed_dir": str(processed),
        "out_root": str(out_root),
        "honesty_level": honesty,
        "n_slides": len(slides),
        "split": "dev",
        "split_check": split_check,
        "checks": checks,
    }, indent=2, sort_keys=True))
    return EXIT_OK


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter,
                                 allow_abbrev=False)
    ap.add_argument("--models-dir", type=Path, default=None, help="default: wsi_ai.runtime.paths.models_dir()")
    ap.add_argument("--model-id", default=None, help="registry directory name of the probed model")
    ap.add_argument("--processed-dir", type=Path, default=None, help="default: wsi_ai.runtime.paths.processed_dir()")
    ap.add_argument("--inference-id", action="append", default=None, help="inf_ + 16 hex; repeatable")
    ap.add_argument("--inference-list", type=Path, default=None, help="file with one inference id per line")
    ap.add_argument("--checks", default=",".join(ALL_CHECKS), help="comma list of randomization,deletion,stability")
    ap.add_argument("--fold-checkpoint", action="append", default=None, type=Path,
                    help="checkpoint directory of a fold model; repeatable; >= 2 for the stability check")
    ap.add_argument("--label-csv", type=Path, default=None, help="labelled CSV; required for a trained model")
    ap.add_argument("--split", default="dev", help="only 'dev' is accepted")
    ap.add_argument("--device", choices=("cpu", "cuda"), default="cpu")
    ap.add_argument("--gpu-lease", choices=("on", "off"), default="on")
    ap.add_argument("--allow-synthetic", action="store_true", help="allow synthetic-provenance models")
    ap.add_argument("--out-root", type=Path, default=None, help="default: the experiments runs directory")
    return ap


def main(argv: list[str] | None = None) -> int:
    try:
        args = build_parser().parse_args(argv)
    except SystemExit as exc:  # argparse: unknown flag or bad value -> 2, --help -> 0
        return int(exc.code) if isinstance(exc.code, int) else EXIT_CONFIG
    try:
        return _run(args)
    except CliError as exc:
        print(json.dumps({"error": exc.error, "message": str(exc), "exit_code": exc.code}), file=sys.stderr)
        return exc.code
    except GpuBusyError as exc:  # never fall back to the CPU (R-26)
        print(json.dumps({"error": "gpu_busy", "reason": exc.reason, "message": str(exc)}), file=sys.stderr)
        return EXIT_GPU_BUSY


if __name__ == "__main__":
    sys.exit(main())
