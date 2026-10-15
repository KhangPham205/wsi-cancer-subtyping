"""Promote a trained checkpoint into the trusted local model registry, with a model card bound to its weights.

The backend only loads checkpoints from its configured registry directory (``WSI_MODELS_DIR``, default
``data/models/checkpoints``). This script is the deliberate step that puts one there: it validates the contract and
the weights checksum, refuses synthetic test fixtures, never overwrites an existing model (bump
``model_id``/``model_version`` instead) and writes ``model_card.json`` (``model-card/1.0``) next to
``checkpoint.json``. The card is built from the CV run and the refit run that produced the checkpoint, validated
against its contract, written into the temporary copy BEFORE the atomic rename, and bound to the checkpoint by
``weights_sha256`` (R-29): the registered V0 is exactly the checkpoint Phase 16 will test. ``checkpoint.json`` is
never modified.

Example::

    python experiments/register_model.py \\
        --checkpoint experiments/runs/<refit run>/checkpoint/<model_id> \\
        --cv-run <cv run id or dir> --refit-run <refit run id or dir>

``--models-dir`` defaults to ``WSI_MODELS_DIR`` (or ``<repo>/data/models/checkpoints``); an explicit value wins.
A trained checkpoint needs BOTH ``--cv-run`` and ``--refit-run`` (inside the experiments runs dir). A CV mean
ROC-AUC strictly above 0.95 looks too good to be true: it needs ``--shortcut-review-note`` (stored in the card).
Runs recorded as SYNTHETIC-TESTED can only be registered with ``--allow-synthetic`` (tests only).

Exit codes: 0 registered, 2 a synthetic checkpoint or synthetic-cohort runs without ``--allow-synthetic`` / a run
directory outside the runs dir / a bad path setting, 3 the target exists, 7 a trained checkpoint without both
runs, an invalid card (errors listed; includes a weights-sha mismatch, a fold checkpoint, a run that does not
belong to the checkpoint), 8 shortcut review required. Neither 4, 5 nor 6 is ever used here.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
import uuid
from pathlib import Path
from typing import Any

from wsi_ai.models.checkpoint import (
    CHECKPOINT_JSON,
    CheckpointContract,
    CheckpointError,
    load_checkpoint,
    read_contract,
)
from wsi_ai.models.model_card import (
    MODEL_CARD_FILE,
    build_model_card,
    build_synthetic_card,
    load_model_card,
    validate_model_card,
)
from wsi_ai.privacy import PrivacyLeakError
from wsi_ai.runtime.paths import PathConfigError, models_dir

EXIT_OK = 0
EXIT_SYNTHETIC = 2
EXIT_EXISTS = 3
EXIT_INVALID = 7
EXIT_SHORTCUT = 8
SHORTCUT_AUC = 0.95  # a CV mean ROC-AUC strictly above this needs a written review note (D-22)
TRAINED_HONESTY = "TRAINED-ON-REAL"


class RegisterError(Exception):
    """A tabled refusal: ``code`` is the exit status, ``problems`` are printed one per line on stderr."""

    def __init__(self, code: int, *problems: str) -> None:
        super().__init__("; ".join(problems))
        self.code = code
        self.problems = list(problems)


def _refuse(contract: CheckpointContract, problems: list[str]) -> RegisterError:
    return RegisterError(EXIT_INVALID, f"Refusing to register '{contract.model_id}':", *[f"  - {p}" for p in problems])


def _fold_problems(contract: CheckpointContract) -> list[str]:
    training = contract.training if isinstance(contract.training, dict) else {}
    cv = training.get("cv")
    if isinstance(cv, dict) and "fold" in cv:
        return ["not a refit checkpoint: this is a CV fold model (training.cv.fold); fold checkpoints are never registered."]
    return []


def _missing_runs(args: argparse.Namespace) -> list[str]:
    return [flag for flag, value in (("--cv-run", args.cv_run), ("--refit-run", args.refit_run)) if value is None]


def _load_runs(args: argparse.Namespace, contract: CheckpointContract) -> tuple[Any, dict[str, Any], list[str]]:
    """``(CV run, refit manifest, problems)``; a path outside the runs dir raises ``PathConfigError`` (exit 2)."""
    import cv_common
    from wsi_ai.evaluation.run_manifest import RunManifestError, load_run_manifest

    cv_dir = cv_common.resolve_run_dir(args.cv_run)
    refit_dir = cv_common.resolve_run_ref(args.refit_run)
    try:
        cv_run = cv_common.load_completed_cv_run(cv_dir)
    except cv_common.CliError as exc:
        raise _refuse(contract, [f"the CV run is not usable: {exc}"]) from None
    try:
        refit_manifest = load_run_manifest(refit_dir)
    except RunManifestError as exc:
        raise _refuse(contract, [f"the refit run is not usable: {exc}"]) from None

    problems: list[str] = []
    if not str(refit_manifest.get("kind", "")).startswith("refit_"):
        problems.append(f"the refit run is not a refit run (kind {refit_manifest.get('kind')!r}).")
    if refit_manifest.get("status") != "completed":
        problems.append(f"the refit run did not complete (status {refit_manifest.get('status')!r}).")
    models = refit_manifest.get("models") if isinstance(refit_manifest.get("models"), list) else []
    listed = [
        m for m in models
        if isinstance(m, dict) and m.get("model_id") == contract.model_id
        and m.get("weights_sha256") == contract.weights_sha256
    ]
    if not listed:
        problems.append("the refit run does not list this checkpoint (model_id and weights_sha256).")
    if refit_manifest.get("test_ids_absent") is not True:
        problems.append("the refit run was not verified free of test ids.")
    if not contract.is_synthetic:
        training = contract.training if isinstance(contract.training, dict) else {}
        cv = training.get("cv") if isinstance(training.get("cv"), dict) else {}
        calibration = contract.calibration if isinstance(contract.calibration, dict) else {}
        split = cv_run.manifest.get("split") if isinstance(cv_run.manifest.get("split"), dict) else {}
        if cv.get("cv_run_id") != cv_run.run_id or calibration.get("source_run_id") != cv_run.run_id:
            problems.append("the CV run is not the one this checkpoint was calibrated from (cv_run_id).")
        if cv.get("cv_split_sha256") != split.get("sha256"):
            problems.append("the CV run used another frozen split than this checkpoint records.")
        if refit_manifest.get("cv_run_id") != cv_run.run_id:
            problems.append("the refit run was not made from this CV run.")
        for name, manifest in (("CV", cv_run.manifest), ("refit", refit_manifest)):
            if manifest.get("honesty_level") != TRAINED_HONESTY and not args.allow_synthetic:
                raise RegisterError(
                    EXIT_SYNTHETIC,
                    f"Refusing to register '{contract.model_id}': the {name} run is "
                    f"{manifest.get('honesty_level')}, not a {TRAINED_HONESTY} run.",
                )
    return cv_run, refit_manifest, problems


def _build_card(
    contract: CheckpointContract, contract_sha256: str, cv_run: Any, refit_manifest: dict[str, Any], note: str | None
) -> dict[str, Any]:
    import cv_common

    if cv_run.bias is None:
        raise _refuse(contract, ["the CV run has no bias files (run analyze_cv.py first)."])
    try:
        task = cv_common.load_run_task(cv_run.manifest, cv_run.run_dir)
    except cv_common.CliError as exc:
        raise _refuse(contract, [str(exc)]) from None
    try:
        card = build_model_card(
            contract,
            cv_summary=cv_run.summary,
            calibration=cv_run.temperature,
            bias=cv_run.bias,
            cv_manifest=cv_run.manifest,
            refit_manifest=refit_manifest,
            task=task,
            shortcut_note=note,
            contract_sha256=contract_sha256,
        )
    except PrivacyLeakError as exc:
        raise _refuse(contract, [f"the card would carry an identifier or a path ({len(exc.findings)} finding(s))."]) from None
    except ValueError as exc:
        text = str(exc).removeprefix("Invalid model card: ")
        raise _refuse(contract, [part for part in text.split("; ") if part]) from None
    mean = ((cv_run.summary.get("metrics") or {}).get("roc_auc") or {}).get("mean")
    if isinstance(mean, (int, float)) and not isinstance(mean, bool) and mean > SHORTCUT_AUC and not note:
        raise RegisterError(
            EXIT_SHORTCUT,
            f"Shortcut review required: the CV mean ROC-AUC is {mean:.4f}, above {SHORTCUT_AUC}. Review the scanner and "
            "magnification x class tables, the probes and the strata in the CV REPORT.md, then register with "
            "--shortcut-review-note \"...\".",
        )
    return card


def _run(args: argparse.Namespace) -> int:
    try:
        contract = read_contract(args.checkpoint)
    except CheckpointError as exc:
        raise RegisterError(EXIT_INVALID, f"Refusing to register: {exc}") from None
    if contract.is_synthetic and not args.allow_synthetic:
        raise RegisterError(EXIT_SYNTHETIC, f"Refusing to register '{contract.model_id}': it is a synthetic test fixture.")
    note = (args.shortcut_review_note or "").strip() or None

    problems = _fold_problems(contract)
    missing = _missing_runs(args)
    if not contract.is_synthetic and missing:
        problems.append(f"a trained checkpoint needs both runs; missing: {', '.join(missing)}.")
    if problems:
        raise _refuse(contract, problems)

    cv_run = refit_manifest = None
    if args.cv_run is not None and args.refit_run is not None:
        cv_run, refit_manifest, run_problems = _load_runs(args, contract)
        if run_problems:
            raise _refuse(contract, run_problems)
    elif args.cv_run is not None or args.refit_run is not None:
        raise _refuse(contract, [f"a run was given without its pair; missing: {', '.join(missing)}."])

    # Full load verifies the SHA-256 and that the weights match the architecture.
    try:
        load_checkpoint(args.checkpoint, allow_synthetic=args.allow_synthetic)
    except CheckpointError as exc:
        raise _refuse(contract, [str(exc)]) from None

    target_root = args.models_dir if args.models_dir is not None else models_dir()
    target = target_root / contract.model_id
    if target.exists():
        raise RegisterError(EXIT_EXISTS, f"Refusing to overwrite existing model '{contract.model_id}'. Use a new model_id.")

    contract_sha256 = hashlib.sha256((args.checkpoint / CHECKPOINT_JSON).read_bytes()).hexdigest()
    if contract.is_synthetic:
        try:
            card = build_synthetic_card(contract, contract_sha256=contract_sha256)
        except ValueError as exc:
            raise _refuse(contract, [str(exc)]) from None
    else:
        card = _build_card(contract, contract_sha256, cv_run, refit_manifest, note)
    errors = validate_model_card(card, contract=contract)
    if errors:
        raise _refuse(contract, errors)

    target_root.mkdir(parents=True, exist_ok=True)
    tmp = target_root / f".{contract.model_id}.tmp-{uuid.uuid4().hex[:8]}"
    shutil.copytree(args.checkpoint, tmp)
    try:
        # The card goes into the temporary copy BEFORE the rename; checkpoint.json is never modified.
        (tmp / MODEL_CARD_FILE).write_text(json.dumps(card, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        if load_model_card(tmp) is None:
            raise _refuse(contract, ["the written card does not load next to its checkpoint."])
        tmp.rename(target)
    except (ValueError, OSError) as exc:
        shutil.rmtree(tmp, ignore_errors=True)
        raise _refuse(contract, [f"the card could not be written: {type(exc).__name__}."]) from None
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    print(f"Registered {contract.model_id} v{contract.model_version} "
          f"(task {contract.task['task_id']}, classes {contract.class_names}) -> {target}")
    print(card["held_out_test"]["text"])
    return EXIT_OK


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--checkpoint", required=True, type=Path)
    ap.add_argument(
        "--models-dir", type=Path, default=None,
        help="trusted registry directory (default: WSI_MODELS_DIR or <repo>/data/models/checkpoints)",
    )
    ap.add_argument("--allow-synthetic", action="store_true", help="tests only")
    ap.add_argument("--cv-run", default=None, metavar="RUN", help="the completed cv_v0 run of the checkpoint (inside the runs dir)")
    ap.add_argument("--refit-run", default=None, metavar="RUN", help="the refit run that produced the checkpoint (inside the runs dir)")
    ap.add_argument("--shortcut-review-note", default=None, metavar="TEXT", help="required when the CV mean ROC-AUC is above 0.95")
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return _run(args)
    except RegisterError as exc:
        print("\n".join(exc.problems), file=sys.stderr)
        return exc.code
    except PathConfigError as exc:  # RunDirError is a subclass
        print(f"Refusing to register: {exc}", file=sys.stderr)
        return EXIT_SYNTHETIC


if __name__ == "__main__":
    sys.exit(main())
