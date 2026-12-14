"""Promote a trained checkpoint into the trusted local model registry, with a model card bound to its weights.

The backend only loads checkpoints from its configured registry directory (``WSI_MODELS_DIR``, default
``data/models/checkpoints``). This script is the deliberate step that puts one there: it validates the contract and
the weights checksum, refuses synthetic test fixtures, never overwrites an existing model (bump
``model_id``/``model_version`` instead) and writes ``model_card.json`` (``model-card/1.0``, or ``/1.1`` for an ablation member) next to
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

Registration is one-way, so every check runs first and nothing is written until all of them pass. A checkpoint is
refused (exit 7, every problem listed) when its refit run has no guard verdict (``refit_guard``), a verdict that is not
a pass, or one that the refit's ``report.json`` metrics do not reproduce under the recorded thresholds (and, for a
TRAINED-ON-REAL run, thresholds other than the canonical protocol v3 guard); when the CV or the refit manifest records
a held-out test access (``test_access_count`` or ``test_lock.access_count_after`` not 0); when a trained contract's
refit is not the protocol v3 rule (fixed epochs, final weights) or the temperature is at its fitting bound; and (07-REVIEW
WR-05, WR-01) when the CV run's temperature or summary metrics differ from what the contract recorded, when a
TRAINED-ON-REAL CV run was analysed with ``n_boot`` other than the protocol's ``bootstrap.B``, or when the live held-out
lock of the frozen split records any access (or another key than the CV run's ``test_set_sha256``).

Phase 9 ablation members (D-37, D-38): ``--cv-run`` / ``--refit-run`` may name a nested run (``<abl>/variants/<V>``,
``refit/<V>``); ``--ablation-run RUN`` (inside the runs dir) reads ``stats/comparisons.json`` into the card's
``ablation`` block and gives the card ``deployment.status = ablation_member`` (a ``model-card/1.1`` card);
``--deployed`` marks the member the PRE-REGISTERED protocol names (``eval_protocol.deployed_variant``), never one the
results favour: another variant exits 2, a protocol file whose sha differs from the one recorded in the checkpoint's
``training.ablation`` and in ``comparisons.json`` exits 3. Neither flag adds an exit code.

Phase 20D-D4 experimental M1 (Route 2, D2 option (a)): ``--experimental`` (with the single repeatable
``--inference-override mixer_config.scan_backend=reference``) registers the M1 refit NEXT TO V4 as
``deployment.status = experimental`` — never deployed, so the deployed-id resolution is unchanged. The CV run is the
M1-style Phase-19/20 layout (``run_config.json`` with variant M1 and the signed protocol, ``summary.json`` with
15/15 units and ``test_access_count`` 0, per-unit ``report.json``/``oof.json``) and the refit run is a
``refit_context_baselines.py`` output (``refit_source.json`` schema ``phase19-refit-source/1``,
``calibration.json``, ``refit_result.json`` status completed with the canonical v3 guard passed). The card carries
the CV model-selection estimate (M1 0.8417, corrected 95% CI [0.7664, 0.9169]), "not selected under ADR-75", no
held-out block, the Owkin non-commercial licence notice, ``encoder_ids: [phikon_v2]`` and the recorded override
plus the K-03a parity note; V4 stays the deployed model and ``experiments/configs/release_v1.yaml`` is untouched.
Real registration happens only after the D3 Kaggle refit lands, with exactly one command::

    python experiments/register_model.py \\
        --checkpoint <refit checkpoint dir> --cv-run phase20d_m1_cv_v2 --refit-run phase20d_m1_refit \\
        --experimental --inference-override mixer_config.scan_backend=reference [--dry-run]

``--dry-run`` runs every check, builds and validates the card and prints ``{dry_run, model_id,
weights_sha256_prefix, target_exists, card}`` as JSON on stdout; it writes nothing (no registry directory, no
temporary copy) and refuses with the same exit codes.

Exit codes: 0 registered (or a dry run passed), 2 a synthetic checkpoint or synthetic-cohort runs without
``--allow-synthetic`` / a run directory outside the runs dir / a bad path setting, 3 the target exists, 7 a trained
checkpoint without both runs, an invalid card or an unregistrable refit (errors listed; includes a weights-sha
mismatch, a fold checkpoint, a run that does not belong to the checkpoint, the guard, held-out accounting, v3 rule
and at-bound refusals above), 8 shortcut review required. Neither 4, 5 nor 6 is ever used here.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import shutil
import sys
import uuid
from pathlib import Path
from typing import Any

from wsi_ai.evaluation.refit_rule import (
    REFIT_RULE_FIXED_EPOCHS,
    WEIGHTS_FINAL_EPOCH,
    RefitRuleError,
    canonical_refit_block,
    evaluate_refit_guard,
)
from wsi_ai.models.checkpoint import (
    CHECKPOINT_JSON,
    WEIGHTS_FILE,
    CheckpointContract,
    CheckpointError,
    load_checkpoint,
    read_contract,
)
from wsi_ai.models.model_card import (
    DEPLOYED_SELECTED_BY,
    DEPLOYMENT_ABLATION_MEMBER,
    DEPLOYMENT_DEPLOYED,
    DEPLOYMENT_EXPERIMENTAL,
    EXPERIMENTAL_OVERRIDE_PATH,
    EXPERIMENTAL_OVERRIDE_VALUE,
    HELD_OUT_NOT_EVALUATED,
    HELD_OUT_NOT_EVALUATED_STATUS,
    BRIER_NOTE,
    HONESTY_NOTE,
    HONESTY_TRAINED,
    MODEL_CARD_FILE,
    MODEL_CARD_SCHEMA_1_1,
    SCOPE_STATEMENT_EN,
    build_model_card,
    build_synthetic_card,
    calibration_qualification,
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
PROTOCOL_V3 = 3  # the refit rule version a registrable checkpoint was made under (ADR-38)
COMPARISONS_SCHEMA = "ablation-comparisons/1.0"  # stats/comparisons.json of an ablation run (09-20, D-32)
HYPOTHESIS_IDS = ("H1", "H2", "H3")  # the confirmatory family of D-32; X1/X2 are descriptive and never enter the card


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


def _is_zero(value: Any) -> bool:
    """True only for the integer 0 (a bool, a float or a missing value is not a verified zero)."""
    return isinstance(value, int) and not isinstance(value, bool) and value == 0


def _access_problems(name: str, manifest: dict[str, Any]) -> list[str]:
    """CR-01 / D-03(f): 'Held-out test: not yet evaluated' is only written for a run with zero recorded accesses."""
    lock = manifest.get("test_lock")
    after = lock.get("access_count_after") if isinstance(lock, dict) else None
    problems: list[str] = []
    for label, value in (("test_access_count", manifest.get("test_access_count")), ("test_lock.access_count_after", after)):
        if not _is_zero(value):
            problems.append(
                f"the {name} run recorded a held-out test access ({label} {value!r}); "
                "a model with a touched held-out set is never registered."
            )
    return problems


def _refit_rule_problems(contract: CheckpointContract, refit_manifest: dict[str, Any]) -> list[str]:
    """GAP-1: only a refit made under the protocol v3 rule (fixed epochs, final weights) is registrable."""
    training = contract.training if isinstance(contract.training, dict) else {}
    refit = training.get("refit") if isinstance(training.get("refit"), dict) else {}
    rule = refit_manifest.get("refit_rule")
    version = rule.get("protocol_version") if isinstance(rule, dict) else None
    if (
        refit.get("rule") == REFIT_RULE_FIXED_EPOCHS
        and refit.get("weights") == WEIGHTS_FINAL_EPOCH
        and isinstance(version, int) and not isinstance(version, bool) and version == PROTOCOL_V3
    ):
        return []
    return ["the refit predates the protocol v3 refit rule (ADR-38) and cannot be registered."]


def _guard_problems(
    contract: CheckpointContract, refit_manifest: dict[str, Any], refit_dir: Path
) -> list[str]:
    """GAP-2: the refit's guard verdict must be a pass that the recorded metrics reproduce under the recorded thresholds
    (canonical ones for a TRAINED-ON-REAL run)."""
    import cv_common

    guard = refit_manifest.get("refit_guard")
    if not isinstance(guard, dict):
        return ["the refit run has no guard verdict (refit_guard); an unjudged refit is never registered."]
    problems: list[str] = []
    if guard.get("passed") is not True:
        problems.append(f"the refit's chance-level guard did not pass (failed: {guard.get('failed')!r}).")
    thresholds = guard.get("thresholds")
    if refit_manifest.get("honesty_level") == TRAINED_HONESTY and thresholds != canonical_refit_block()["guard"]:
        problems.append("the refit's guard thresholds are not the canonical protocol v3 guard.")
    try:
        metrics = cv_common.read_json_file(refit_dir / "report.json", "the refit report.json").get("metrics")
        if not isinstance(metrics, dict):
            raise RefitRuleError("the refit report.json has no metrics")
        recomputed = evaluate_refit_guard(
            metrics.get("train") or {}, metrics.get("inner_val") or {}, thresholds if isinstance(thresholds, dict) else {},
            num_classes=len(contract.class_names),
        )
    except (cv_common.CliError, RefitRuleError) as exc:
        problems.append(f"the refit's guard verdict could not be recomputed: {exc}")
    else:
        if recomputed["passed"] != guard.get("passed") or recomputed["failed"] != guard.get("failed"):
            problems.append(
                "the refit's recorded guard verdict does not match the verdict recomputed from its report.json "
                "metrics and recorded thresholds."
            )
    return problems


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _binding_problems(contract: CheckpointContract, cv_run: Any) -> list[str]:
    """07-REVIEW WR-05: the card numbers come from run files that ``analyze_cv.py`` can rewrite after the refit, so they
    must still agree with what the checkpoint recorded; ``n_boot`` is bound to the protocol for TRAINED-ON-REAL runs."""
    problems: list[str] = []
    training = contract.training if isinstance(contract.training, dict) else {}
    cv = training.get("cv") if isinstance(training.get("cv"), dict) else {}
    calibration = contract.calibration if isinstance(contract.calibration, dict) else {}

    recorded_t, run_t = calibration.get("temperature"), cv_run.temperature.get("temperature")
    if not (_is_number(recorded_t) and _is_number(run_t) and recorded_t == run_t):
        problems.append(
            f"the CV run's calibration/temperature.json temperature ({run_t!r}) is not the temperature the checkpoint "
            f"was calibrated with ({recorded_t!r}); the CV run was re-analysed after the refit."
        )

    stored = cv.get("summary") if isinstance(cv.get("summary"), dict) else {}
    metrics = cv_run.summary.get("metrics") if isinstance(cv_run.summary.get("metrics"), dict) else {}
    if not stored:
        problems.append("the checkpoint records no training.cv.summary to bind the CV summary to.")
    for metric, fields in stored.items():
        current = metrics.get(metric) if isinstance(metrics.get(metric), dict) else {}
        if not isinstance(fields, dict) or any(current.get(key) != value for key, value in fields.items()):
            problems.append(
                f"the CV run's cv/summary.json {metric} differs from the checkpoint's training.cv.summary; "
                "the CV run was re-analysed after the refit."
            )

    if cv_run.manifest.get("honesty_level") == TRAINED_HONESTY:
        analysis = cv_run.manifest.get("analysis") if isinstance(cv_run.manifest.get("analysis"), dict) else {}
        bootstrap = cv_run.protocol.get("bootstrap") if isinstance(cv_run.protocol, dict) else None
        expected = bootstrap.get("B") if isinstance(bootstrap, dict) else None
        if analysis.get("n_boot") != expected or not isinstance(expected, int) or isinstance(expected, bool):
            problems.append(
                f"the CV run was analysed with n_boot {analysis.get('n_boot')!r}, not the protocol's bootstrap.B "
                f"({expected!r}); a trained registration needs the pre-registered bootstrap size."
            )
    problems.extend(_live_lock_problems(cv_run))
    return problems


def _live_lock_problems(cv_run: Any) -> list[str]:
    """07-REVIEW WR-01 (amendment: any held-out access count but 0 refuses): re-read the live lock of the frozen split."""
    import cv_common
    from wsi_ai.evaluation.test_lock import TestLock

    record = (cv_run.manifest.get("inputs") or {}).get("cv_split")
    try:
        split_path = cv_common.resolve_recorded_path(record.get("path") if isinstance(record, dict) else None)
        split = json.loads(split_path.read_bytes().decode("utf-8"))
        if isinstance(record, dict) and record.get("sha256") != cv_common.sha256_file(split_path):
            return ["the frozen split differs from the file the CV run recorded; the held-out lock cannot be trusted."]
        lock = TestLock.from_cv_split_dict(split)
        count = lock.access_count()
    except (cv_common.CliError, OSError, ValueError):
        return ["the held-out test lock of the CV run's frozen split cannot be read."]
    problems: list[str] = []
    recorded_key = (cv_run.manifest.get("split") or {}).get("test_set_sha256")
    if lock.test_set_sha256 != recorded_key:
        problems.append("the held-out test lock key is not the CV run's test_set_sha256.")
    if not _is_zero(count):
        problems.append(
            f"the held-out test lock currently records {count} access(es); a model whose held-out set was touched "
            "is never registered."
        )
    return problems


def _load_runs(args: argparse.Namespace, contract: CheckpointContract) -> tuple[Any, dict[str, Any], list[str]]:
    """``(CV run, refit manifest, problems)``; a path outside the runs dir raises ``PathConfigError`` (exit 2)."""
    import cv_common
    from wsi_ai.evaluation.run_manifest import RunManifestError, load_run_manifest

    cv_dir = cv_common.resolve_run_ref(args.cv_run)  # DR-03: a nested <abl>/variants/<V> is a run too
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
    for name, manifest in (("CV", cv_run.manifest), ("refit", refit_manifest)):
        problems.extend(_access_problems(name, manifest))
    problems.extend(_guard_problems(contract, refit_manifest, refit_dir))
    if not contract.is_synthetic:
        problems.extend(_refit_rule_problems(contract, refit_manifest))
        training = contract.training if isinstance(contract.training, dict) else {}
        cv = training.get("cv") if isinstance(training.get("cv"), dict) else {}
        calibration = contract.calibration if isinstance(contract.calibration, dict) else {}
        if calibration.get("at_bound") is not False:
            problems.append("the temperature is at its fitting bound (calibration.at_bound is not false).")
        split = cv_run.manifest.get("split") if isinstance(cv_run.manifest.get("split"), dict) else {}
        if cv.get("cv_run_id") != cv_run.run_id or calibration.get("source_run_id") != cv_run.run_id:
            problems.append("the CV run is not the one this checkpoint was calibrated from (cv_run_id).")
        if cv.get("cv_split_sha256") != split.get("sha256"):
            problems.append("the CV run used another frozen split than this checkpoint records.")
        if refit_manifest.get("cv_run_id") != cv_run.run_id:
            problems.append("the refit run was not made from this CV run.")
        problems.extend(_binding_problems(contract, cv_run))
        for name, manifest in (("CV", cv_run.manifest), ("refit", refit_manifest)):
            if manifest.get("honesty_level") != TRAINED_HONESTY and not args.allow_synthetic:
                raise RegisterError(
                    EXIT_SYNTHETIC,
                    f"Refusing to register '{contract.model_id}': the {name} run is "
                    f"{manifest.get('honesty_level')}, not a {TRAINED_HONESTY} run.",
                )
    return cv_run, refit_manifest, problems


def _cv_protocol(contract: CheckpointContract, cv_run: Any) -> tuple[dict[str, Any], str]:
    """``(frozen protocol mapping, sha256 of the file)`` of the protocol the CV run's config names (the live frozen file,
    resolved against the config's recorded original location like ``analyze_cv.py`` does)."""
    import cv_common

    recorded = cv_run.manifest.get("config") if isinstance(cv_run.manifest.get("config"), dict) else {}
    try:
        cfg = cv_common.load_cv_config(cv_run.run_dir / "config.yaml")
        path = cv_common.resolve_ref(cv_common.resolve_recorded_path(recorded.get("path")), cfg["eval_protocol"])
        protocol = cv_common.load_frozen_protocol(path)
        return protocol, cv_common.sha256_file(path)
    except (cv_common.CliError, OSError) as exc:
        raise _refuse(contract, [f"the frozen protocol of the CV run is not usable: {exc}"]) from None


def _hypothesis(entry: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": entry.get("id"),
        "comparison": f"{entry.get('a')} vs {entry.get('b')}",
        "mean_delta": entry.get("mean_delta"),
        "ci95": entry.get("ci95"),
        "p_holm": entry.get("p_holm"),
        "conclusion_code": entry.get("conclusion_code"),
        "wording": entry.get("wording"),
    }


def _ablation_block(
    contract: CheckpointContract, doc: dict[str, Any], run_name: str, *, trained_real: bool
) -> tuple[dict[str, Any] | None, list[str]]:
    """The card's ``ablation`` block (D-37) from a ``comparisons.json`` mapping, and the problems with it."""
    problems: list[str] = []
    # a trained card carries the ablation block as authoritative: an ABSENT schema / test_access_count is not a verified
    # value (WR-03). Only the synthetic path keeps the lenient defaults (hand-written fixtures).
    schema = doc.get("schema") if trained_real else doc.get("schema", COMPARISONS_SCHEMA)
    if schema != COMPARISONS_SCHEMA:
        problems.append(f"stats/comparisons.json is not a {COMPARISONS_SCHEMA} file.")
    if doc.get("run_id") != run_name:
        problems.append("stats/comparisons.json names another run than the ablation run directory.")
    if trained_real and doc.get("complete") is not True:
        problems.append("stats/comparisons.json is not complete (complete is not true); a trained registration needs the full ablation.")
    count = doc.get("test_access_count")
    if trained_real and "test_access_count" not in doc:
        problems.append("stats/comparisons.json records no test_access_count; a trained registration needs a verified zero.")
    elif (count is not None or trained_real) and not _is_zero(count):
        problems.append(f"stats/comparisons.json records a held-out test access (test_access_count {count!r}).")
    entries = doc.get("comparisons") if isinstance(doc.get("comparisons"), list) else []
    by_id = {e.get("id"): e for e in entries if isinstance(e, dict)}
    hypotheses = []
    for hid in HYPOTHESIS_IDS:
        if hid not in by_id:
            problems.append(f"stats/comparisons.json has no {hid} comparison.")
        else:
            hypotheses.append(_hypothesis(by_id[hid]))
    label = doc.get("estimate_label")
    if not (isinstance(label, str) and label.strip()):
        problems.append("stats/comparisons.json has no estimate_label.")
    note = doc.get("detectable_delta_note")
    if not (isinstance(note, str) and note.strip()):
        from wsi_ai.evaluation.wording import detectable_delta_statement

        refit = contract.training.get("refit") if isinstance(contract.training.get("refit"), dict) else {}
        try:
            note = detectable_delta_statement(int(refit.get("train_n")) + int(refit.get("inner_val_n")))
        except (TypeError, ValueError):
            problems.append("stats/comparisons.json has no detectable_delta_note and the contract has no development-set size.")
            note = None
    if problems:
        return None, problems
    return {
        "run_id": run_name,
        "estimate_label": label,
        "hypotheses": hypotheses,
        "detectable_delta_note": note,
    }, []


def _ablation_problems(
    args: argparse.Namespace, contract: CheckpointContract, cv_run: Any
) -> tuple[dict[str, Any] | None, dict[str, Any] | None, list[str]]:
    """``(ablation block, deployment block, problems)`` for ``--ablation-run`` / ``--deployed`` (D-37, D-38).

    ``(None, None, [])`` when neither flag is given. ``--deployed`` for any variant but the frozen protocol's
    ``deployed_variant`` raises exit 2, a protocol file whose sha differs from the one recorded in
    ``training.ablation`` or in ``comparisons.json`` raises exit 3; everything else is an exit-7 problem. The deployed
    variant is read from the pre-registered protocol, never from the results (T-09-58).
    """
    import cv_common

    if args.ablation_run is None and not args.deployed:
        return None, None, []
    training = contract.training if isinstance(contract.training, dict) else {}
    block = training.get("ablation") if isinstance(training.get("ablation"), dict) else {}
    variant, recorded_sha = block.get("variant_id"), block.get("eval_protocol_sha256")
    if not (isinstance(variant, str) and variant) or not (isinstance(recorded_sha, str) and recorded_sha):
        return None, None, [(
            "the checkpoint contract has no training.ablation block (variant_id, eval_protocol_sha256); "
            "only an ablation member can be registered with --ablation-run or --deployed."
        )]
    protocol, protocol_sha = _cv_protocol(contract, cv_run)
    if args.deployed and variant != protocol.get("deployed_variant"):
        raise RegisterError(
            EXIT_SYNTHETIC,
            f"Refusing to register '{contract.model_id}' as deployed: variant {variant} is not the protocol's "
            f"pre-registered deployed_variant ({protocol.get('deployed_variant')}).",
        )
    if protocol_sha != recorded_sha:
        raise RegisterError(
            EXIT_EXISTS,
            f"Refusing to register '{contract.model_id}': the protocol file differs from the sha recorded in the "
            "checkpoint's training.ablation (it was edited after the run).",
        )

    ablation = None
    if args.ablation_run is not None:
        abl_dir = cv_common.resolve_run_ref(args.ablation_run)
        try:
            doc = cv_common.read_json_file(abl_dir / "stats" / "comparisons.json", "stats/comparisons.json")
        except cv_common.CliError as exc:
            return None, None, [f"the ablation run is not usable: {exc}"]
        if doc.get("protocol_sha256") != protocol_sha:
            raise RegisterError(
                EXIT_EXISTS,
                f"Refusing to register '{contract.model_id}': stats/comparisons.json was made under another protocol "
                "file (protocol_sha256 differs).",
            )
        trained_real = cv_run.manifest.get("honesty_level") == TRAINED_HONESTY
        ablation, problems = _ablation_block(contract, doc, abl_dir.name, trained_real=trained_real)
        if problems:
            return None, None, problems
        run_id = block.get("ablation_run_id")
        if (run_id is not None or trained_real) and run_id != abl_dir.name:
            return None, None, [
                "the checkpoint's training.ablation names another ablation run than --ablation-run "
                "(or records no ablation_run_id)."
            ]

    if args.deployed:
        deployment = {
            "status": DEPLOYMENT_DEPLOYED, "variant_id": variant, "selected_by": DEPLOYED_SELECTED_BY,
            "eval_protocol_sha256": protocol_sha,
        }
    else:
        deployment = {"status": DEPLOYMENT_ABLATION_MEMBER, "variant_id": variant, "eval_protocol_sha256": protocol_sha}
    return ablation, deployment, []


def _build_card(
    contract: CheckpointContract,
    contract_sha256: str,
    cv_run: Any,
    refit_manifest: dict[str, Any],
    note: str | None,
    *,
    ablation: dict[str, Any] | None = None,
    deployment: dict[str, Any] | None = None,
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
            ablation=ablation,
            deployment=deployment,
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


# --------------------------------------------------------------------------- Phase-19/20 experimental M1 (20D-D4)
M1_CV_VARIANT = "M1"
M1_CV_REPEATS = 3
M1_CV_FOLDS = 5
M1_CV_N_UNITS = M1_CV_REPEATS * M1_CV_FOLDS
#: The signed Phase-19 protocol pin of the M1 CV run (20D-DEMO-PLAN.md D1; 20D-01 notebook asserts the same pins).
M1_PROTOCOL_SHA256 = "7f6d4242f1ba6e09d4c6ba3040990312f94801004727810262df6183ec3d7799"
M1_REFIT_SOURCE_SCHEMA = "phase19-refit-source/1"
M1_CALIBRATION_SCHEMA = "phase19-calibration/1"
M1_REFIT_RESULT_SCHEMA = "phase19-refit-result/1"
M1_CV_LABEL = "model-selection estimate (CV, 15 units); not selected under ADR-75"
#: D2 option (a): the reference scan is the same model within the K-03a tolerance; the refit-logits parity
#: record is produced when the D3 refit lands, so the card cites K-03a and names the pending record honestly.
M1_PARITY_NOTE = (
    "Reference scan matches the mamba_ssm kernel within atol 2e-3: K-03a kernel parity test, and the 20D refit "
    "parity record on this checkpoint's weights (3 development bags, smallest/median/largest, max abs logit "
    "difference below 1e-5, same predicted class; .planning/phases/20-transmil-vs-mambamil/20B-MAMBA-RUN.md)."
)


def _parse_inference_overrides(args: argparse.Namespace) -> dict[str, str] | None:
    """The ``--inference-override KEY=VALUE`` mapping, or ``None`` without the flag.

    Only ``mixer_config.scan_backend=reference`` is accepted (exit 2 otherwise); ``--experimental`` requires
    the flag and the flag requires ``--experimental``.
    """
    raw = list(args.inference_override or [])
    if args.experimental and not raw:
        raise RegisterError(EXIT_SYNTHETIC, "Refusing to register: --experimental requires --inference-override KEY=VALUE.")
    if not args.experimental and raw:
        raise RegisterError(EXIT_SYNTHETIC, "Refusing to register: --inference-override needs --experimental.")
    parsed: dict[str, str] = {}
    for item in raw:
        key, sep, value = item.partition("=")
        if not sep or not key:
            raise RegisterError(
                EXIT_SYNTHETIC, f"Refusing to register: bad --inference-override {item!r} (want KEY=VALUE)."
            )
        parsed[key] = value
    if args.experimental and (
        set(parsed) != {EXPERIMENTAL_OVERRIDE_PATH}
        or parsed.get(EXPERIMENTAL_OVERRIDE_PATH) != EXPERIMENTAL_OVERRIDE_VALUE
    ):
        raise RegisterError(
            EXIT_SYNTHETIC,
            f"Refusing to register: only {EXPERIMENTAL_OVERRIDE_PATH}={EXPERIMENTAL_OVERRIDE_VALUE} "
            "is accepted as --inference-override.",
        )
    return parsed or None


def _m1_sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _load_m1_runs(
    args: argparse.Namespace, contract: CheckpointContract
) -> tuple[dict[str, Any] | None, list[str]]:
    """``(bundle, problems)`` for the M1-style CV dir and the ``refit_context_baselines.py`` refit dir.

    Both refs resolve inside the experiments runs dir (the unchanged containment rule). The checks mirror the
    cv_v0 refusals: a non-zero test access, a failed or non-canonical guard, an at-bound temperature and a
    refit/checkpoint mismatch each refuse.
    """
    import cv_common

    cv_dir = cv_common.resolve_run_ref(args.cv_run)
    refit_dir = cv_common.resolve_run_ref(args.refit_run)
    try:
        config = cv_common.read_json_file(cv_dir / "run_config.json", "run_config.json")
        summary = cv_common.read_json_file(cv_dir / "summary.json", "summary.json")
    except cv_common.CliError as exc:
        return None, [f"the M1 CV run is not usable: {exc}"]
    try:
        refit_source = cv_common.read_json_file(refit_dir / "refit_source.json", "refit_source.json")
        calibration = cv_common.read_json_file(refit_dir / "calibration.json", "calibration.json")
        refit_result = cv_common.read_json_file(refit_dir / "refit_result.json", "refit_result.json")
    except cv_common.CliError as exc:
        return None, [f"the M1 refit run is not usable: {exc}"]

    problems: list[str] = []
    if config.get("variant") != M1_CV_VARIANT:
        problems.append(f"the CV run is not an M1 run (variant {config.get('variant')!r}).")
    if config.get("protocol_status") != "signed":
        problems.append(f"the CV run protocol is not signed (protocol_status {config.get('protocol_status')!r}).")
    if config.get("protocol_sha256") != M1_PROTOCOL_SHA256:
        problems.append("the CV run protocol is not the signed Phase-19 protocol.")
    lr = config.get("learning_rate")
    if not _is_number(lr):
        problems.append("the CV run has no numeric learning_rate.")
    if summary.get("variant") != M1_CV_VARIANT:
        problems.append(f"the CV summary is not an M1 summary (variant {summary.get('variant')!r}).")
    if summary.get("n_units_completed") != M1_CV_N_UNITS or summary.get("n_units_expected") != M1_CV_N_UNITS:
        problems.append(
            f"the CV run completed {summary.get('n_units_completed')} of {summary.get('n_units_expected')} units; "
            f"an M1 registration needs {M1_CV_N_UNITS}."
        )
    if not _is_zero(summary.get("test_access_count")):
        problems.append(
            f"the CV run recorded a held-out test access (test_access_count {summary.get('test_access_count')!r}); "
            "a model with a touched held-out set is never registered."
        )
    if summary.get("protocol_sha256") != config.get("protocol_sha256"):
        problems.append("the CV summary protocol differs from the run_config protocol.")
    roc = (summary.get("metrics") or {}).get("roc_auc") if isinstance(summary.get("metrics"), dict) else None
    if not isinstance(roc, dict) or not _is_number(roc.get("mean")):
        problems.append("the CV summary has no roc_auc mean.")
    else:
        ci95 = roc.get("ci95")
        if not (isinstance(ci95, (list, tuple)) and len(ci95) == 2 and all(_is_number(v) for v in ci95)):
            problems.append("the CV summary roc_auc has no two-number ci95.")

    best_epochs: list[int] = []
    if not problems:
        for repeat in range(M1_CV_REPEATS):
            for fold in range(M1_CV_FOLDS):
                unit = cv_dir / f"r{repeat}f{fold}"
                try:
                    report = cv_common.read_json_file(unit / "report.json", f"r{repeat}f{fold}/report.json")
                    oof = unit / "oof.json"
                    rows = json.loads(oof.read_text(encoding="utf-8"))
                except (cv_common.CliError, OSError, ValueError):
                    problems.append(f"the CV unit r{repeat}f{fold} report.json/oof.json is missing or unreadable.")
                    continue
                unit_ref = report.get("unit") if isinstance(report, dict) else None
                if (
                    not isinstance(unit_ref, dict)
                    or unit_ref.get("repeat") != repeat
                    or unit_ref.get("fold") != fold
                ):
                    problems.append(f"the CV unit r{repeat}f{fold} report does not match its directory.")
                    continue
                best = report.get("best_epoch")
                if not isinstance(best, int) or isinstance(best, bool) or best < 1:
                    problems.append(f"the best_epoch of CV unit r{repeat}f{fold} is not an integer >= 1.")
                    continue
                if not isinstance(rows, list) or not rows or any(
                    not isinstance(row, dict) or row.get("repeat") != repeat or row.get("fold") != fold
                    for row in rows
                ):
                    problems.append(f"the CV unit r{repeat}f{fold} OOF rows do not match their fold.")
                    continue
                best_epochs.append(best)
        distribution = summary.get("best_epoch_distribution") if isinstance(summary, dict) else None
        values = distribution.get("values") if isinstance(distribution, dict) else None
        if isinstance(values, list):
            as_int: list[int] = []
            for value in values:
                if isinstance(value, bool) or not isinstance(value, (int, float)) or value != int(value):
                    problems.append("the CV summary best_epoch_distribution.values holds a non-integral epoch.")
                    break
                as_int.append(int(value))
            else:
                if sorted(as_int) != sorted(best_epochs):
                    problems.append("the CV unit best epochs differ from the summary best_epoch_distribution.")

    if refit_source.get("schema") != M1_REFIT_SOURCE_SCHEMA:
        problems.append(f"refit_source.json is not a {M1_REFIT_SOURCE_SCHEMA} file.")
    if refit_source.get("variant") != M1_CV_VARIANT:
        problems.append(f"the refit run is not an M1 refit (variant {refit_source.get('variant')!r}).")
    if refit_source.get("protocol_sha256") != M1_PROTOCOL_SHA256:
        problems.append("the refit run protocol is not the signed Phase-19 protocol.")
    if refit_source.get("best_epochs") != best_epochs:
        problems.append("the refit best_epochs differ from the CV unit best epochs.")
    selected = refit_source.get("selected_epochs")
    if not isinstance(selected, int) or isinstance(selected, bool) or selected < 1:
        problems.append("the refit selected_epochs is not an integer >= 1.")
    try:
        config_sha = _m1_sha(cv_dir / "run_config.json")
        summary_sha = _m1_sha(cv_dir / "summary.json")
    except OSError:
        problems.append("the CV run_config.json/summary.json cannot be re-read for the refit binding.")
    else:
        if refit_source.get("cv_config_sha256") != config_sha:
            problems.append("the refit run was not made from this CV run (cv_config_sha256).")
        if refit_source.get("cv_summary_sha256") != summary_sha:
            problems.append("the refit run was not made from this CV summary (cv_summary_sha256).")

    if calibration.get("schema") != M1_CALIBRATION_SCHEMA:
        problems.append(f"calibration.json is not a {M1_CALIBRATION_SCHEMA} file.")
    if calibration.get("at_bound") is not False:
        problems.append("the temperature is at its fitting bound (calibration.at_bound is not false).")
    temperature = calibration.get("temperature")
    if not _is_number(temperature) or not 0 < float(temperature) <= 1000.0:
        problems.append(f"calibration.temperature {temperature!r} is not a finite number with 0 < T <= 1000.")
    for block in ("before", "after_crossfit"):
        metrics = calibration.get(block)
        if not isinstance(metrics, dict) or any(
            not _is_number(metrics.get(key)) for key in ("brier", "ece_em5", "nll")
        ):
            problems.append(f"the calibration {block} block is incomplete (needs brier, ece_em5, nll).")

    if refit_result.get("schema") != M1_REFIT_RESULT_SCHEMA:
        problems.append(f"refit_result.json is not a {M1_REFIT_RESULT_SCHEMA} file.")
    if refit_result.get("variant") != M1_CV_VARIANT:
        problems.append(f"the refit result is not an M1 result (variant {refit_result.get('variant')!r}).")
    if refit_result.get("status") != "completed":
        problems.append(f"the refit run did not complete (status {refit_result.get('status')!r}).")
    guard = refit_result.get("guard")
    if not isinstance(guard, dict) or guard.get("passed") is not True:
        problems.append(f"the refit's chance-level guard did not pass (failed: {(guard or {}).get('failed')!r}).")
    if isinstance(guard, dict) and guard.get("thresholds") != canonical_refit_block()["guard"]:
        problems.append("the refit's guard thresholds are not the canonical protocol v3 guard.")
    if refit_result.get("epochs") != selected:
        problems.append("the refit result epochs differ from the refit source selected_epochs.")
    if refit_result.get("temperature") != temperature:
        problems.append("the refit result temperature differs from the calibration temperature.")
    if refit_result.get("learning_rate") != lr:
        problems.append("the refit result learning rate differs from the CV learning rate.")
    try:
        source_sha = _m1_sha(refit_dir / "refit_source.json")
        calibration_sha = _m1_sha(refit_dir / "calibration.json")
        checkpoint_sha = _m1_sha(args.checkpoint / "checkpoint.json")
        weights_sha = _m1_sha(args.checkpoint / WEIGHTS_FILE)
    except OSError:
        problems.append("the refit files or the checkpoint files cannot be re-read for the binding.")
    else:
        if refit_result.get("source_sha256") != source_sha:
            problems.append("the refit result source_sha256 does not match refit_source.json.")
        if refit_result.get("calibration_sha256") != calibration_sha:
            problems.append("the refit result calibration_sha256 does not match calibration.json.")
        if refit_result.get("checkpoint_sha256") != checkpoint_sha:
            problems.append("the refit result checkpoint_sha256 does not match the given checkpoint.")
        if refit_result.get("weights_sha256") != weights_sha:
            problems.append("the refit result weights_sha256 does not match the given checkpoint weights.")
        if contract.weights_sha256 != weights_sha:
            problems.append("the checkpoint weights do not match the SHA-256 in checkpoint.json.")

    training = contract.training if isinstance(contract.training, dict) else {}
    cv_block = training.get("cv") if isinstance(training.get("cv"), dict) else {}
    refit_block = training.get("refit") if isinstance(training.get("refit"), dict) else {}
    if cv_block.get("cv_split_sha256") != refit_source.get("split_sha256"):
        problems.append("the checkpoint was trained on another frozen split than the refit run records.")
    if (
        refit_block.get("rule") != REFIT_RULE_FIXED_EPOCHS
        or refit_block.get("weights") != WEIGHTS_FINAL_EPOCH
        or refit_block.get("epochs") != selected
    ):
        problems.append("the checkpoint predates the protocol v3 refit rule (ADR-38) and cannot be registered.")

    if problems:
        return None, problems
    return {
        "cv_dir": cv_dir,
        "refit_dir": refit_dir,
        "config": config,
        "summary": summary,
        "roc": roc,
        "best_epochs": best_epochs,
        "refit_source": refit_source,
        "calibration": calibration,
        "refit_result": refit_result,
    }, []


def _assemble_experimental_m1_card(
    contract: CheckpointContract,
    contract_sha256: str,
    bundle: dict[str, Any],
    overrides: dict[str, str],
) -> dict[str, Any]:
    """The experimental M1 card (assembled, not built: M1 has no V-variant for :func:`build_model_card`).

    The card has no ``training_data`` block (no task config in this run layout) and no ``bias_checks``
    (no bias files in this run layout); both omissions are recorded in the 20D-D4 summary. Everything else
    mirrors the trained card: the CV estimate, the calibration qualification, the D-30 limitations, the
    experimental deployment block with the single allow-listed override, the Owkin notice and the parity note.
    """
    from wsi_ai.models.model_card import (
        _encoders_block,
        _limitations,
        _mapping,
        _model_block,
        _required_license_notice,
        describe_architecture,
    )
    from wsi_ai.privacy import PrivacyLeakError

    summary, roc = bundle["summary"], bundle["roc"]
    temperature_block = _mapping(bundle["calibration"])
    encoders = _encoders_block(contract, v11=True)
    card_calibration = dict(contract.calibration) if isinstance(contract.calibration, dict) else {}
    card_calibration["before"] = dict(temperature_block.get("before"))
    shipped_fits = _mapping(temperature_block.get("after_crossfit"))
    for key, fallback in (
        ("at_bound", temperature_block.get("at_bound")),
        ("n_fits_at_bound", shipped_fits.get("n_fits_at_bound")),
        ("per_repeat_t", temperature_block.get("per_repeat_t")),
    ):
        if key not in card_calibration:
            card_calibration[key] = copy.deepcopy(fallback)
    card_calibration["qualification"] = calibration_qualification(temperature_block)
    if temperature_block.get("transfer_note") is not None:
        card_calibration["transfer_note"] = temperature_block["transfer_note"]
    card_calibration["note"] = " ".join(
        part for part in (card_calibration.get("note"), BRIER_NOTE) if part
    )
    training = contract.training if isinstance(contract.training, dict) else {}
    card = {
        "schema": MODEL_CARD_SCHEMA_1_1,
        "model": _model_block(contract, contract_sha256, None, None, v11=True),
        "encoders": encoders,
        "task": {
            "task_id": contract.task.get("task_id"),
            "task_name": contract.task.get("task_name"),
            "class_names": contract.class_names,
            "class_display_names": None,
            "vi_status": "UNVERIFIED",
            "scope_statement": {"en": SCOPE_STATEMENT_EN, "vi": None},
        },
        "protocol": {
            "cv": copy.deepcopy(dict(training.get("cv") or {})),
            "refit": copy.deepcopy(dict(training.get("refit") or {})),
            "eval_protocol_sha256": M1_PROTOCOL_SHA256,
            "lr": {"value": bundle["config"].get("learning_rate")},
        },
        "cv_estimate": {
            "metric": "roc_auc",
            "mean": roc.get("mean"),
            "sd": roc.get("sd"),
            "ci95": copy.deepcopy(roc.get("ci95")),
            "ci_method": roc.get("ci_method"),
            "J": M1_CV_N_UNITS,
            "label": M1_CV_LABEL,
        },
        "metrics": {
            "cv": copy.deepcopy(summary.get("metrics")),
            "pooled_oof": copy.deepcopy(summary.get("pooled_oof")),
        },
        "held_out_test": {
            "status": HELD_OUT_NOT_EVALUATED_STATUS,
            "text": HELD_OUT_NOT_EVALUATED,
            "test_access_count": summary.get("test_access_count"),
        },
        "calibration": card_calibration,
        "confidence_bands": None,
        "honesty_level": TRAINED_HONESTY,
        "honesty_note": HONESTY_NOTE,
        "limitations": _limitations(contract, encoders),
        "provenance": {
            "cv_run_id": bundle["cv_dir"].name,
            "refit_run_id": bundle["refit_dir"].name,
            "refit_result_sha256": _m1_sha(bundle["refit_dir"] / "refit_result.json"),
            "run_honesty_levels": {"cv": TRAINED_HONESTY, "refit": TRAINED_HONESTY},
        },
        "deployment": {"status": DEPLOYMENT_EXPERIMENTAL, "eval_protocol_sha256": M1_PROTOCOL_SHA256},
        "inference_overrides": dict(overrides),
        "parity_note": M1_PARITY_NOTE,
    }
    required = _required_license_notice(encoders, None)
    if required is not None:
        card["license_notice"] = required
    try:
        from wsi_ai.privacy import scan_public_payload
        from wsi_ai.models.model_card import URL_FIELDS

        findings = scan_public_payload(card, url_fields=URL_FIELDS, forbid_internal_ids=True)
    except PrivacyLeakError as exc:
        raise ValueError(f"the card would carry an identifier or a path ({len(exc.findings)} finding(s)).") from None
    if findings:
        raise ValueError(f"the card would carry an identifier or a path ({len(findings)} finding(s)).")
    errors = validate_model_card(card, contract=contract)
    if errors:
        raise ValueError("Invalid model card: " + "; ".join(errors))
    return card


def _build_experimental_m1_card(
    contract: CheckpointContract,
    contract_sha256: str,
    bundle: dict[str, Any],
    overrides: dict[str, str],
) -> dict[str, Any]:
    """The validated experimental M1 card, with the same shortcut-review gate as the trained path."""
    try:
        card = _assemble_experimental_m1_card(contract, contract_sha256, bundle, overrides)
    except (ValueError, KeyError, TypeError) as exc:
        text = str(exc).removeprefix("Invalid model card: ")
        raise _refuse(contract, [part for part in text.split("; ") if part]) from None
    mean = bundle["roc"].get("mean")
    if isinstance(mean, (int, float)) and not isinstance(mean, bool) and mean > SHORTCUT_AUC:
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
    # Flag misuse exits 2 like the other run-dir/path refusals, before any run is read.
    overrides = _parse_inference_overrides(args)

    problems = _fold_problems(contract)
    missing = _missing_runs(args)
    if args.experimental:
        if contract.is_synthetic:
            problems.append("--experimental needs a trained checkpoint; a synthetic fixture has none of the runs it reads.")
        if missing:
            problems.append(f"an experimental checkpoint needs both runs; missing: {', '.join(missing)}.")
        if args.ablation_run is not None or args.deployed:
            problems.append("--experimental cannot be combined with --ablation-run/--deployed.")
    elif not contract.is_synthetic and missing:
        problems.append(f"a trained checkpoint needs both runs; missing: {', '.join(missing)}.")
    if contract.is_synthetic and (args.ablation_run is not None or args.deployed):
        problems.append("--ablation-run and --deployed describe a trained ablation member; a synthetic fixture has none.")
    if problems:
        raise _refuse(contract, problems)

    cv_run = refit_manifest = m1_bundle = None
    if args.experimental:
        m1_bundle, run_problems = _load_m1_runs(args, contract)
        if run_problems:
            raise _refuse(contract, run_problems)
    elif args.cv_run is not None and args.refit_run is not None:
        cv_run, refit_manifest, run_problems = _load_runs(args, contract)
        if run_problems:
            raise _refuse(contract, run_problems)
    elif args.cv_run is not None or args.refit_run is not None:
        raise _refuse(contract, [f"a run was given without its pair; missing: {', '.join(missing)}."])

    ablation = deployment = None
    deployed_variant = None
    if cv_run is not None:
        ablation, deployment, ablation_problems = _ablation_problems(args, contract, cv_run)
        if ablation_problems:
            raise _refuse(contract, ablation_problems)
        if args.deployed:  # the protocol's variant, read again so the validator checks the card against the protocol
            deployed_variant = _cv_protocol(contract, cv_run)[0].get("deployed_variant")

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
    elif args.experimental:
        assert m1_bundle is not None and overrides is not None
        card = _build_experimental_m1_card(contract, contract_sha256, m1_bundle, overrides)
    else:
        card = _build_card(
            contract, contract_sha256, cv_run, refit_manifest, note, ablation=ablation, deployment=deployment
        )
    errors = validate_model_card(card, contract=contract, deployed_variant=deployed_variant)
    if errors:
        raise _refuse(contract, errors)

    if args.dry_run:
        # The card already passed validate_model_card and scan_public_payload(forbid_internal_ids=True), so this
        # carries no identifier or path. Nothing is created: no registry directory, no temporary copy.
        print(json.dumps(
            {
                "dry_run": True,
                "model_id": contract.model_id,
                "weights_sha256_prefix": contract.weights_sha256[:12],
                "target_exists": False,
                "card": card,
            },
            indent=2, allow_nan=False,
        ))
        return EXIT_OK

    target_root.mkdir(parents=True, exist_ok=True)
    tmp = target_root / f".{contract.model_id}.tmp-{uuid.uuid4().hex[:8]}"
    try:
        shutil.copytree(args.checkpoint, tmp)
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
    ap.add_argument(
        "--ablation-run", default=None, metavar="RUN",
        help="the Phase 9 ablation run (inside the runs dir) whose stats/comparisons.json goes into the card",
    )
    ap.add_argument(
        "--deployed", action="store_true",
        help="mark the member as the deployed model; only the variant the frozen protocol names (deployed_variant) is accepted",
    )
    ap.add_argument(
        "--dry-run", action="store_true",
        help="run every check, then print the card that would be written as JSON and write nothing",
    )
    ap.add_argument("--shortcut-review-note", default=None, metavar="TEXT", help="required when the CV mean ROC-AUC is above 0.95")
    ap.add_argument("--experimental", action="store_true",
                    help="register NEXT TO the deployed model as deployment.status experimental (never deployed)")
    ap.add_argument("--inference-override", action="append", default=[], metavar="KEY=VALUE",
                    help="recorded inference override (repeatable; only "
                    f"{EXPERIMENTAL_OVERRIDE_PATH}={EXPERIMENTAL_OVERRIDE_VALUE} is accepted)")
    ap.epilog = (
        "Real M1 registration (after the D3 Kaggle refit lands):\n"
        "  python experiments/register_model.py \\\n"
        "      --checkpoint <refit checkpoint dir> --cv-run phase20d_m1_cv_v2 --refit-run phase20d_m1_refit \\\n"
        f"      --experimental --inference-override {EXPERIMENTAL_OVERRIDE_PATH}={EXPERIMENTAL_OVERRIDE_VALUE} [--dry-run]"
    )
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
