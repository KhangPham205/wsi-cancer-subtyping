"""Freeze (or verify) the site-preserved 5x3 CV split of the Phase 7 baseline (BAS-02; D-13, R-41).

Thin CLI over :mod:`wsi_ai.tasks.cv_freeze`. One Phase 5 call over the FULL labeled dataset builds the
split; the file is written once by Phase 5's ``write_cv_split`` (plus its ``.sha256`` sidecar), pinned to the
cohort extraction registry, and never overwritten. ``created_at`` and the provenance of the freeze go into
``experiments/runs/tcga_nsclc_cv_split_v1/run_manifest.json``, never into the split file.

Write::

    python experiments/freeze_cv_split.py \\
        --task-config experiments/configs/tcga_nsclc_luad_lusc.yaml \\
        --protocol experiments/configs/eval_protocol.yaml \\
        --extractions data/splits/tcga_nsclc_luad_lusc/cohort_extractions_v1.json

Verify (rebuilds the split with the same single call and compares the bytes with Phase 5's canonical form)::

    python experiments/freeze_cv_split.py ... --verify

Relative arguments resolve against the repository root, never the working directory. ``--out`` defaults to
``<splits dir>/<task_id>/cv_split_v1.json`` and must stay inside the splits directory.

Patient-grouped sensitivity split (Phase 9, FUS-05, D-39): the same single Phase 5 call with the protocol's
``cv.sensitivity`` overlay, written next to the primary split as ``cv_split_patient_v1.json``::

    python experiments/freeze_cv_split.py ... --grouping patient --purpose sensitivity \\
        --primary-split data/splits/tcga_nsclc_luad_lusc/cv_split_v1.json

The primary split is loaded through Phase 5 with its ``.sha256`` sidecar verified; the sensitivity split must
equal the primary's configuration with only ``grouping``, ``test_strategy`` and ``fold_columns`` replaced and
must hold the primary's held-out set (same ``test.slide_ids_sha256``, hence the same TestLock key). Its run
manifest is ``tcga_nsclc_cv_split_patient_v1``; ``--verify`` takes the same flags.

Exit codes (shared D-05 table): 0 ok, 2 configuration (task, protocol, paths, protocol drift from R-41,
inconsistent --grouping / --purpose / --primary-split), 3 integrity (sha mismatch, split quality, existing file,
verify difference, primary_split_mismatch, split_config_drift, test_set_mismatch), 4 the label-free run-dir scan
found an identifier. Errors are one JSON object on stderr; stdout is one JSON summary (counts and shas only).
"""

from __future__ import annotations

import argparse
import dataclasses
import hashlib
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from wsi_ai.datasets.cohort_batch import COHORT_EXTRACTIONS_SCHEMA, is_real_cohort
from wsi_ai.evaluation.cv_analysis import scan_run_dir
from wsi_ai.evaluation.protocol import (
    ProtocolError,
    load_protocol,
    protocol_file_sha256,
)
from wsi_ai.evaluation.run_manifest import RunManifestError, write_run_manifest
from wsi_ai.runtime.paths import (
    PathConfigError,
    PathLeakError,
    assert_run_dir_allowed,
    experiments_runs_dir,
    relative_to_repo,
    repo_root,
    resolved_paths_summary,
    splits_dir,
)
from wsi_ai.tasks.cv_freeze import (
    FrozenSplitConfigError,
    FrozenSplitIntegrityError,
    assert_frozen_split,
    build_frozen_split,
    extraction_pins,
    frozen_split_config,
    verify_frozen_split,
)
from wsi_ai.tasks.labels import LabelValidationError, load_labeled_dataset
from wsi_ai.tasks.splits import CVSplitError, load_cv_split, write_cv_split
from wsi_ai.tasks.task_config import TaskConfigError, load_task_config

EXIT_OK = 0
EXIT_CONFIG = 2
EXIT_INTEGRITY = 3
EXIT_SCAN = 4
SPLIT_NAME = "cv_split_v1.json"
RUN_ID = "tcga_nsclc_cv_split_v1"
RUN_KIND = "freeze_split"
SENSITIVITY_SPLIT_NAME = "cv_split_patient_v1.json"
SENSITIVITY_RUN_ID = "tcga_nsclc_cv_split_patient_v1"
SENSITIVITY_PURPOSE = "sensitivity"


class CliError(Exception):
    """A tabled failure: one JSON object on stderr and ``code`` as the exit status."""

    def __init__(self, code: int, error: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.error = error


def _resolve(value: Path) -> Path:
    path = Path(value)
    return path if path.is_absolute() else repo_root() / path


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _sidecar_sha(path: Path) -> str | None:
    """The sha256 a ``<name>.sha256`` sidecar states, or None when there is no sidecar."""
    sidecar = path.with_name(path.name + ".sha256")
    if not sidecar.is_file():
        return None
    fields = sidecar.read_text(encoding="utf-8").split()
    return fields[0] if fields else ""


def _load_registry(path: Path) -> tuple[dict[str, Any], str]:
    if not path.is_file():
        raise CliError(EXIT_CONFIG, "config", "the --extractions file does not exist")
    sha = _sha256_file(path)
    stated = _sidecar_sha(path)
    if stated is None:
        raise CliError(EXIT_INTEGRITY, "registry_sidecar_missing", "the extraction registry has no .sha256 sidecar")
    if stated != sha:
        raise CliError(EXIT_INTEGRITY, "registry_sha_mismatch", "the extraction registry differs from its .sha256 sidecar")
    try:
        registry = json.loads(path.read_bytes().decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise CliError(EXIT_INTEGRITY, "registry_unreadable", "the extraction registry is not valid JSON") from None
    if not isinstance(registry, dict) or registry.get("schema") != COHORT_EXTRACTIONS_SCHEMA:
        raise CliError(EXIT_INTEGRITY, "registry_unreadable", f"the extraction registry is not a {COHORT_EXTRACTIONS_SCHEMA} file")
    return registry, sha


def _check_mode(args: argparse.Namespace) -> bool:
    """True for the patient-grouped sensitivity mode; exit 2 for any inconsistent flag combination (D-39)."""
    sensitivity = args.grouping == "patient"
    if sensitivity:
        if args.purpose != SENSITIVITY_PURPOSE:
            raise CliError(EXIT_CONFIG, "config", "--grouping patient requires --purpose sensitivity")
        if args.primary_split is None:
            raise CliError(EXIT_CONFIG, "config", "--grouping patient requires --primary-split")
    elif args.purpose != "primary" or args.primary_split is not None:
        raise CliError(
            EXIT_CONFIG, "config", "--purpose sensitivity and --primary-split are only valid with --grouping patient"
        )
    return sensitivity


def _load_primary(path: Path, dataset: Any) -> tuple[Any, str]:
    """The primary split through Phase 5 with its sidecar verified (T-09-44); returns ``(split, file sha256)``."""
    if not path.is_file():
        raise CliError(EXIT_CONFIG, "config", "the --primary-split file does not exist")
    sha = _sha256_file(path)
    stated = _sidecar_sha(path)
    if stated is None:
        raise CliError(EXIT_INTEGRITY, "primary_split_mismatch", "the primary split has no .sha256 sidecar")
    if stated != sha:
        raise CliError(EXIT_INTEGRITY, "primary_split_mismatch", "the primary split differs from its .sha256 sidecar")
    try:
        primary = load_cv_split(path, dataset)
    except CVSplitError as exc:
        raise CliError(EXIT_INTEGRITY, "primary_split_mismatch", f"the primary split cannot be loaded: {exc}") from None
    if primary.extra.get("purpose") == SENSITIVITY_PURPOSE or primary.config.grouping != "site":
        raise CliError(EXIT_INTEGRITY, "primary_split_mismatch", "--primary-split is not a primary (site-grouped) split")
    return primary, sha


def _load_inputs(args: argparse.Namespace) -> SimpleNamespace:
    sensitivity = _check_mode(args)
    split_name = SENSITIVITY_SPLIT_NAME if sensitivity else SPLIT_NAME
    run_id = SENSITIVITY_RUN_ID if sensitivity else RUN_ID
    try:
        task_path = _resolve(args.task_config)
        protocol_path = _resolve(args.protocol)
        registry_path = _resolve(args.extractions)
    except PathConfigError as exc:
        raise CliError(EXIT_CONFIG, "config", str(exc)) from None
    if not task_path.is_file():
        raise CliError(EXIT_CONFIG, "config", "the --task-config file does not exist")
    try:
        task = load_task_config(task_path)
        if task.dataset_manifest is None:
            raise CliError(EXIT_CONFIG, "config", "the task config has no dataset_manifest")
        dataset = load_labeled_dataset(task.dataset_manifest, task, data_dir=None, require_files=False)
    except (TaskConfigError, LabelValidationError) as exc:
        raise CliError(EXIT_CONFIG, "config", str(exc)) from None
    except OSError:
        raise CliError(EXIT_CONFIG, "config", "the label table of the task config cannot be read") from None
    try:
        protocol = load_protocol(protocol_path)  # frozen is required
        protocol_sha = protocol_file_sha256(protocol_path)
    except ProtocolError as exc:
        raise CliError(EXIT_CONFIG, "config", "; ".join(exc.problems)) from None
    try:
        config = frozen_split_config(protocol, task, sensitivity=sensitivity)
    except FrozenSplitConfigError as exc:
        raise CliError(EXIT_CONFIG, "protocol_drift", str(exc)) from None
    registry, registry_sha = _load_registry(registry_path)
    primary, primary_sha = None, None
    if sensitivity:
        try:
            primary_path = _resolve(args.primary_split)
        except PathConfigError as exc:
            raise CliError(EXIT_CONFIG, "config", str(exc)) from None
        primary, primary_sha = _load_primary(primary_path, dataset)
    try:
        splits_root = splits_dir().resolve()
        out = _resolve(args.out) if args.out is not None else splits_root / task.task_id / split_name
        out = out.resolve()
        run_dir = assert_run_dir_allowed(experiments_runs_dir() / run_id)
    except PathConfigError as exc:
        raise CliError(EXIT_CONFIG, "config", str(exc)) from None
    if out == splits_root or not out.is_relative_to(splits_root):
        raise CliError(EXIT_CONFIG, "config", "--out must lie inside the splits directory")
    return SimpleNamespace(
        task=task, dataset=dataset, protocol=protocol, protocol_sha=protocol_sha, config=config,
        registry=registry, registry_sha=registry_sha, out=out, run_dir=run_dir,
        sensitivity=sensitivity, run_id=run_id, primary=primary, primary_sha=primary_sha,
        extra_fields=(
            {"purpose": SENSITIVITY_PURPOSE, "primary_split_sha256": primary_sha} if sensitivity else None
        ),
    )


def _summary(inputs: SimpleNamespace, mode: str, split_sha: str, split: Any) -> dict[str, Any]:
    dataset = inputs.dataset
    held_out = len(split.test)
    summary = {
        "mode": mode,
        "task_id": inputs.task.task_id,
        "honesty_level": _honesty(inputs.task),
        "n_slides": len(dataset.samples),
        "n_dev_slides": len(dataset.samples) - held_out,
        "n_test_slides": held_out,
        "n_repeats": split.config.n_repeats,
        "n_outer_folds": len(split.folds),
        "n_extraction_pins": len(extraction_pins(inputs.registry)),
        "split_sha256": split_sha,
        "test_set_sha256": split.test_set_sha256,
        "eval_protocol_sha256": inputs.protocol_sha,
        "cohort_extractions_sha256": inputs.registry_sha,
        "split_path": relative_to_repo(inputs.out),
        "resolved_paths": resolved_paths_summary(out=inputs.out, run_dir=inputs.run_dir),
    }
    if inputs.sensitivity:
        summary.update(grouping="patient", purpose=SENSITIVITY_PURPOSE, primary_split_sha256=inputs.primary_sha)
    return summary


def _honesty(task: Any) -> str:
    return "REAL-VERIFIED" if is_real_cohort(task) else "SYNTHETIC-TESTED"


def _remove_written(out: Path) -> None:
    out.unlink(missing_ok=True)
    out.with_name(out.name + ".sha256").unlink(missing_ok=True)


def _assert_sensitivity_matches_primary(split: Any, primary: Any) -> None:
    """The sensitivity split is the primary's configuration with exactly three fields replaced, on the same test set."""
    want = dataclasses.replace(primary.config, grouping="patient", test_strategy="predefined", fold_columns=None)
    if split.config != want:
        raise CliError(
            EXIT_INTEGRITY, "split_config_drift",
            "the sensitivity configuration is not the primary configuration with only grouping, test_strategy and "
            "fold_columns replaced",
        )
    if split.test_set_sha256 != primary.test_set_sha256:
        raise CliError(
            EXIT_INTEGRITY, "test_set_mismatch",
            "the sensitivity split's held-out set differs from the primary split's (test.slide_ids_sha256)",
        )


def _freeze(inputs: SimpleNamespace) -> int:
    out, sidecar = inputs.out, inputs.out.with_name(inputs.out.name + ".sha256")
    if out.exists() or sidecar.exists():
        raise CliError(EXIT_INTEGRITY, "split_exists", "the frozen split already exists and is never overwritten")
    expected_folds = inputs.config.n_folds * inputs.config.n_repeats
    try:
        split, extra = build_frozen_split(
            inputs.dataset, inputs.protocol, inputs.registry,
            protocol_sha256=inputs.protocol_sha, extractions_sha256=inputs.registry_sha,
            sensitivity=inputs.sensitivity, extra_fields=inputs.extra_fields,
        )
        if inputs.sensitivity:
            _assert_sensitivity_matches_primary(split, inputs.primary)  # BEFORE anything is written
        try:
            split_sha = write_cv_split(out, split, inputs.dataset, extra=extra)
        except FileExistsError:
            raise CliError(EXIT_INTEGRITY, "split_exists", "the frozen split already exists and is never overwritten") from None
        try:  # re-assert the file exactly as every later consumer will load it
            loaded = load_cv_split(out, inputs.dataset)
            assert_frozen_split(loaded, inputs.dataset, inputs.registry, expected_folds=expected_folds)
        except (CVSplitError, FrozenSplitIntegrityError):
            _remove_written(out)  # only the files this invocation just created
            raise
    except (CVSplitError, FrozenSplitIntegrityError) as exc:
        raise CliError(EXIT_INTEGRITY, "integrity", str(exc)) from None
    task = inputs.task
    try:
        write_run_manifest(
            inputs.run_dir,
            run_id=inputs.run_id,
            kind=RUN_KIND,
            honesty_level=_honesty(task),
            data={
                "task_id": task.task_id,
                "dataset_sha256": inputs.dataset.sha256,
                "label_csv_sha256": inputs.protocol["label_csv_sha256"],
                "cohort_id": inputs.protocol["cohort_id"],
                "source": "cohort",
            },
            split={
                "kind": "cv",
                "path": relative_to_repo(out),
                "sha256": split_sha,
                "test_set_sha256": split.test_set_sha256,
            },
            extra={
                "provenance": {
                    "eval_protocol_sha256": inputs.protocol_sha,
                    "cohort_extractions_sha256": inputs.registry_sha,
                    "repeat_index_base": extra["repeat_index_base"],
                    **(
                        {"purpose": SENSITIVITY_PURPOSE, "primary_split_sha256": inputs.primary_sha}
                        if inputs.sensitivity
                        else {}
                    ),
                }
            },
        )
    except (RunManifestError, PathLeakError) as exc:
        raise CliError(EXIT_INTEGRITY, "run_manifest", f"the split was written but its run manifest failed: {exc}") from None
    scan = scan_run_dir(inputs.run_dir, check_test_ids=False)  # label-free: barcodes and UUIDs only
    if not scan["clean"]:
        raise CliError(
            EXIT_SCAN, "run_dir_scan",
            f"the freeze run directory holds {len(scan['identifier_hits'])} identifier finding(s)",
        )
    print(json.dumps(_summary(inputs, "freeze", split_sha, split), indent=2))
    return EXIT_OK


def _verify(inputs: SimpleNamespace) -> int:
    out = inputs.out
    if not out.is_file():
        raise CliError(EXIT_INTEGRITY, "split_missing", "there is no frozen split to verify")
    try:
        same = verify_frozen_split(
            out, inputs.dataset, inputs.protocol, inputs.registry,
            protocol_sha256=inputs.protocol_sha, extractions_sha256=inputs.registry_sha,
            sensitivity=inputs.sensitivity, extra_fields=inputs.extra_fields,
        )
        loaded = load_cv_split(out, inputs.dataset)
    except (CVSplitError, FrozenSplitIntegrityError) as exc:
        raise CliError(EXIT_INTEGRITY, "integrity", str(exc)) from None
    if inputs.sensitivity:
        _assert_sensitivity_matches_primary(loaded, inputs.primary)
    if not same:
        raise CliError(EXIT_INTEGRITY, "verify_failed", "the split file differs from the bytes a fresh freeze writes")
    split_sha = _sha256_file(out)
    stated = _sidecar_sha(out)
    if stated is not None and stated != split_sha:
        raise CliError(EXIT_INTEGRITY, "verify_failed", "the split file differs from its .sha256 sidecar")
    print(json.dumps({**_summary(inputs, "verify", split_sha, loaded), "verified": True}, indent=2))
    return EXIT_OK


def _run(args: argparse.Namespace) -> int:
    inputs = _load_inputs(args)
    return _verify(inputs) if args.verify else _freeze(inputs)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--task-config", required=True, type=Path)
    ap.add_argument("--protocol", required=True, type=Path)
    ap.add_argument("--extractions", required=True, type=Path)
    ap.add_argument(
        "--out", default=None, type=Path,
        help="default: <splits dir>/<task_id>/cv_split_v1.json (cv_split_patient_v1.json for --grouping patient)",
    )
    ap.add_argument(
        "--grouping", choices=("site", "patient"), default="site",
        help="site: the primary split (default); patient: the sensitivity split (needs --purpose sensitivity)",
    )
    ap.add_argument("--purpose", choices=("primary", SENSITIVITY_PURPOSE), default="primary")
    ap.add_argument(
        "--primary-split", default=None, type=Path,
        help="the frozen primary split the sensitivity split inherits its held-out set from (sidecar verified)",
    )
    ap.add_argument("--verify", action="store_true", help="rebuild and byte-compare instead of writing")
    args = ap.parse_args(argv)
    try:
        return _run(args)
    except CliError as exc:
        print(json.dumps({"error": exc.error, "message": str(exc), "exit_code": exc.code}), file=sys.stderr)
        return exc.code


if __name__ == "__main__":
    sys.exit(main())
