"""Write the held-out result of an evaluated run into a registered model card, bound to the evaluated weights (EVV-03; D-33, D-34, R-29).

::

    python experiments/update_model_card.py --run-dir <run id or run dir> --model-id <registered model id>
        [--shortcut-review-note TEXT] [--dry-run]

This is the ONLY writer of held-out numbers into a registered card. The registry directory comes from
``wsi_ai.runtime.paths.models_dir`` (``WSI_MODELS_DIR``), the model directory from ``ModelRegistry.resolve_dir`` (the
model id is confined to a direct child of the registry, T-16-80) and ``--run-dir`` from ``resolve_run_dir`` (a direct
child of the experiments runs directory). Nothing is trained, scored or fitted and no lock is touched: the numbers come
from the files the run already holds (the LATEST rerun of each, the access-1 files stay on disk).

Binding (R-29, T-16-76). The registered ``checkpoint.json`` ``weights_sha256`` must equal, in full, the
``weights_sha256`` of a frozen member of the run's ``test/test_access_set.json`` (the registered name is an alias of that
member), the weights file must hash to it, the existing card must carry the same weights (and prefix) and the metrics file
of the run must hold that member under the same weights prefix; otherwise exit 3 and nothing is written. The access set
itself must still be the subject the freeze recorded in the run manifest and the access record carries.

The block comes from ``heldout.held_out_card_block`` (metrics, calibration, the access record and, only when the attention
checks ran on this member's exact weights, the attention summary; otherwise ``attention_checks`` is null with a reason) and
is applied with ``model_card.apply_held_out_results``. The resulting card is validated twice before it can replace the
registered file: ``validate_model_card`` against the checkpoint contract and ``load_model_card`` on a sibling temporary
model directory (a copy of ``checkpoint.json`` plus the new card). Only then are the before and after copies written to
``<run>/model_cards/<model_id>.before.json`` and ``.after.json`` (the before copy is the card as it was before the FIRST
update of this run and is never overwritten) and ``model_card.json`` alone is replaced with ``os.replace``.
``checkpoint.json`` and the weights file are hashed before and after: they are never modified, so ``inference_id`` is
unaffected (D-33).

A deployed member whose held-out ROC-AUC is above 0.95 (or whose ``cv_vs_test.json`` says ``shortcut_review_required``)
needs ``--shortcut-review-note``; the note is stored in the block's ``shortcut_review``. A SYNTHETIC-TESTED run is never
written into a card (its numbers are a pipeline check).

``--dry-run`` runs every check, prints ``{dry_run, model_id, ..., card}`` and writes nothing (no temporary directory, no
copy). The module imports no torch (tested); ``cv_common`` and ``analyze_cv`` pull torch in, so the error shape and the
hashing are small local copies.

Exit codes follow the shared table of the Phase 16 CLIs (D-40); stderr carries one JSON line
``{error, reason, message, exit_code}``:

====  ==============================================================================================================
exit  reason codes
====  ==============================================================================================================
0     ok
2     ``config_invalid`` (a model or run file that cannot be read), ``run_dir_outside_runs``,
      ``synthetic_run_refused`` (a SYNTHETIC-TESTED run)
3     ``frozen_set_mismatch`` (the weights are not a frozen member of the evaluated access set, or a file belongs to
      another subject)
4     ``no_recorded_access`` (the run holds no recorded access of the held-out test)
7     ``model_card_invalid`` (the card cannot be read, the block cannot be built or the resulting card is invalid)
8     ``shortcut_review_note_required``
====  ==============================================================================================================

stdout ends with the line of :func:`wsi_ai.evaluation.test_lock.access_count_line` whenever an access is recorded.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sys
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from wsi_ai.evaluation import heldout
from wsi_ai.evaluation.test_lock import access_count_line, recorded_access_count, subject_sha256
from wsi_ai.models.checkpoint import CHECKPOINT_JSON, CheckpointError, read_contract
from wsi_ai.models.model_card import (
    HELD_OUT_RANDOMISATION_FLAG_LEVEL,
    HELD_OUT_RANDOMISATION_LEVELS,
    MODEL_CARD_FILE,
    apply_held_out_results,
    load_model_card,
    validate_model_card,
)
from wsi_ai.models.model_registry import ModelNotFoundError, ModelRegistry
from wsi_ai.runtime.paths import (
    PathConfigError,
    RunDirError,
    models_dir,
    relative_to_repo,
    resolve_run_dir,
)

TRAINED = "TRAINED-ON-REAL"
ACCESS_SET_SCHEMA = "heldout-access-set/1.0"
TEST_DIR = "test"
ACCESS_SET_FILE = f"{TEST_DIR}/test_access_set.json"
ACCESS_RECORD_FILE = "test_access.json"
CARDS_DIR = "model_cards"
SHORTCUT_AUC = heldout.SHORTCUT_ROC_AUC_THRESHOLD  # strictly above this the deployed member needs a review note (D-21)
#: Deletion check of the card summary: the removal fraction (percent of patches) whose mean drop difference is shown.
DELETION_Q = 10
RERUN_DIR = re.compile(r"^rerun_(\d+)$")
_SHA256_HEX = re.compile(r"[0-9a-f]{64}")
_CHUNK = 1 << 20

EXIT_OK, EXIT_CONFIG, EXIT_INTEGRITY, EXIT_TEST_REFUSED, EXIT_CARD_INVALID, EXIT_SHORTCUT = 0, 2, 3, 4, 7, 8
#: reason code -> exit code (the subset of the D-40 table this CLI can raise).
REASON_EXIT: dict[str, int] = {
    "config_invalid": EXIT_CONFIG,
    "run_dir_outside_runs": EXIT_CONFIG,
    "synthetic_run_refused": EXIT_CONFIG,
    "frozen_set_mismatch": EXIT_INTEGRITY,
    "no_recorded_access": EXIT_TEST_REFUSED,
    "model_card_invalid": EXIT_CARD_INVALID,
    "shortcut_review_note_required": EXIT_SHORTCUT,
}


# --------------------------------------------------------------------------- errors
class UpdateError(Exception):
    """A tabled failure: one JSON object on stderr ``{error, reason, message, exit_code}`` and ``code`` as the exit status."""

    def __init__(self, reason: str, message: str, **extra: Any) -> None:
        super().__init__(message)
        self.reason = reason
        self.code = REASON_EXIT[reason]
        self.extra = extra

    def payload(self) -> dict[str, Any]:
        return {"error": self.reason, "reason": self.reason, "message": str(self), "exit_code": self.code, **self.extra}


def _config_error(message: str) -> UpdateError:
    return UpdateError("config_invalid", message)


def _mismatch(message: str) -> UpdateError:
    return UpdateError("frozen_set_mismatch", message)


def _card_invalid(message: str) -> UpdateError:
    return UpdateError("model_card_invalid", message)


# --------------------------------------------------------------------------- reading
def _read_json(path: Path, what: str) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise _config_error(f"{what} is missing or not readable JSON.") from None


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(_CHUNK), b""):
            digest.update(block)
    return digest.hexdigest()


def _is_count(value: Any, minimum: int = 0) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= minimum


def _mapping(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _rerun_numbers(test_dir: Path) -> list[int]:
    found = []
    for entry in test_dir.iterdir() if test_dir.is_dir() else ():
        match = RERUN_DIR.fullmatch(entry.name)
        if match and entry.is_dir():
            found.append(int(match.group(1)))
    return sorted(found)


def _completed_result_reruns(test_dir: Path, reruns: list[int]) -> list[int]:
    """The reruns whose result files were published completely: ``metrics.json`` is moved last (``publish_outputs``), so a
    rerun directory without it is an unfinished publish and none of its files may be read (WR-02)."""
    return [n for n in reruns if (test_dir / f"rerun_{n}" / "metrics.json").is_file()]


@dataclass
class RunFiles:
    """The run, read once: the manifest, the access set, the access record and the LATEST rerun of each result file.

    ``latest_n[name]`` is the rerun number of ``latest[name]`` (0 = access 1). ``attention`` is ``None`` when the attention
    stage has not run. ``record`` is the access record of the evaluation the metrics come from (``test/test_access.json``
    or ``test/rerun_<n>/test_access.json``).
    """

    run_id: str
    manifest: dict[str, Any]
    access_set: dict[str, Any]
    record: dict[str, Any]
    latest: dict[str, dict[str, Any]]
    latest_n: dict[str, int]
    attention: dict[str, Any] | None
    lock_count: int | None = None

    @property
    def access_count(self) -> int:
        """The larger of the run manifest's count and the lock's (WR-01): the manifest of a run is stale after a counted
        second access in another run directory, and a card must never say fewer accesses than the lock holds."""
        return max(int(self.manifest["test_access_count"]), self.lock_count or 0)

    @property
    def rerun_count(self) -> int:
        return len(self.manifest.get("reruns") or [])


def _load_manifest(run_dir: Path) -> dict[str, Any]:
    """The run manifest of a TRAINED-ON-REAL run with a recorded access, else the tabled refusal (honesty before access)."""
    try:
        manifest = json.loads((run_dir / "run_manifest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        manifest = None
    if not isinstance(manifest, dict):
        raise UpdateError("no_recorded_access", "This run holds no readable manifest and no recorded access of the held-out test.")
    if manifest.get("honesty_level") != TRAINED:
        raise UpdateError(
            "synthetic_run_refused",
            "A SYNTHETIC-TESTED run is never written into a model card: its numbers are a pipeline check, not performance.",
        )
    return manifest


def load_run_files(run_dir: Path, manifest: dict[str, Any]) -> RunFiles:
    """Read the run (read only). A run without a recorded access is exit 4; an unreadable file is exit 2; a file of another
    subject, or an access set that is not the frozen subject, is exit 3."""
    test_dir = run_dir / TEST_DIR
    count = manifest.get("test_access_count")
    if not _is_count(count, 1) or not (test_dir / "metrics.json").is_file() or not (test_dir / ACCESS_RECORD_FILE).is_file():
        raise UpdateError(
            "no_recorded_access", "This run holds no recorded access of the held-out test (no test/test_access.json); nothing to write."
        )
    subject = manifest.get("subject_sha256")
    document = _read_json(run_dir / ACCESS_SET_FILE, "test/test_access_set.json")
    if not isinstance(document, dict) or document.get("schema") != ACCESS_SET_SCHEMA or not isinstance(document.get("members"), list):
        raise _mismatch(f"test/test_access_set.json is not a {ACCESS_SET_SCHEMA} document.")
    live = subject_sha256({key: value for key, value in document.items() if key != "created_at"})
    if live != subject:
        raise _mismatch("test/test_access_set.json differs from the subject the freeze recorded in the run manifest.")
    first_record = _read_json(test_dir / ACCESS_RECORD_FILE, "test/test_access.json")
    if not isinstance(first_record, dict) or first_record.get("subject_sha256") != subject:
        raise _mismatch("test/test_access.json belongs to another frozen set than the run manifest.")

    reruns = _rerun_numbers(test_dir)
    completed = _completed_result_reruns(test_dir, reruns)
    latest: dict[str, dict[str, Any]] = {}
    latest_n: dict[str, int] = {}
    for name in ("metrics.json", "calibration.json", "cv_vs_test.json", "attention_checks.json"):
        path = test_dir / name
        if not path.is_file():
            if name == "attention_checks.json":
                continue  # the attention stage has not run: the card says so
            raise _config_error(f"test/{name} is missing from the run.")
        payload, number = _read_json(path, f"test/{name}"), 0
        # the result files come from ONE completed evaluation; the attention file is a single atomic file of its own
        for n in reruns if name == "attention_checks.json" else completed:
            candidate = test_dir / f"rerun_{n}" / name
            if candidate.is_file():
                payload, number = _read_json(candidate, f"test/rerun_{n}/{name}"), n
        if not isinstance(payload, dict):
            raise _config_error(f"test/{name} is not a JSON object.")
        if payload.get("subject_sha256") not in (None, subject):
            raise _mismatch(f"test/{name} belongs to another frozen set than the run manifest.")
        if payload.get("honesty_level") not in (None, TRAINED):
            raise UpdateError(
                "synthetic_run_refused", f"test/{name} is not a {TRAINED} result; a pipeline check is never written into a card."
            )
        latest[name], latest_n[name] = payload, number

    number = latest_n["metrics.json"]
    record = first_record
    if number > 0:
        record = _read_json(test_dir / f"rerun_{number}" / ACCESS_RECORD_FILE, f"test/rerun_{number}/test_access.json")
        if not isinstance(record, dict) or record.get("subject_sha256") != subject:
            raise _mismatch(f"test/rerun_{number}/test_access.json belongs to another frozen set than the run manifest.")
    return RunFiles(
        run_id=str(manifest.get("run_id") or run_dir.name),
        manifest=manifest,
        access_set=document,
        record=record,
        latest={k: v for k, v in latest.items() if k != "attention_checks.json"},
        latest_n=latest_n,
        attention=latest.get("attention_checks.json"),
        lock_count=recorded_access_count(manifest),
    )


# --------------------------------------------------------------------------- the registered model
@dataclass
class RegisteredModel:
    model_id: str
    directory: Path
    contract: Any
    weights_sha256: str
    card: dict[str, Any]
    checkpoint_sha256: str


def load_registered_model(model_id: str) -> RegisteredModel:
    """The registered model (``ModelRegistry.resolve_dir`` confines the id), its contract and its current card.

    The weights file must hash to the contract's ``weights_sha256`` (T-16-76). A missing model or contract is exit 2 and a card
    that cannot be read is exit 7.
    """
    registry = ModelRegistry(models_dir(), allow_synthetic=True)
    try:
        directory = registry.resolve_dir(model_id)
        contract = read_contract(directory)
    except (ModelNotFoundError, CheckpointError, OSError):
        raise _config_error("The model is not a registered model of the models directory.") from None
    weights = contract.weights_sha256
    if contract.model_id != model_id or not isinstance(weights, str) or not _SHA256_HEX.fullmatch(weights):
        raise _config_error("The registered checkpoint does not record its own model id and weights_sha256.")
    weights_name = str(contract.weights_file)
    weights_path = directory / weights_name
    if Path(weights_name).name != weights_name or not weights_path.is_file():
        raise _mismatch("The registered weights file is missing.")
    if _file_sha256(weights_path) != weights:
        raise _mismatch("The registered weights file does not hash to the weights_sha256 its checkpoint records.")
    try:
        card = json.loads((directory / MODEL_CARD_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise _card_invalid("The registered model has no readable model_card.json.") from None
    if not isinstance(card, dict):
        raise _card_invalid("The registered model_card.json is not a JSON object.")
    return RegisteredModel(
        model_id=model_id, directory=directory, contract=contract, weights_sha256=weights, card=card,
        checkpoint_sha256=_file_sha256(directory / CHECKPOINT_JSON),
    )


def bind_member(run: RunFiles, model: RegisteredModel) -> dict[str, Any]:
    """The frozen access-set member whose full ``weights_sha256`` is the registered one (R-29), else exit 3.

    The existing card must be bound to the same weights (full hash and prefix), and the run's metrics must hold that member
    under the same 12-hex weights prefix.
    """
    matches = sorted(
        (m for m in run.access_set["members"] if isinstance(m, dict) and m.get("role") == "frozen" and m.get("weights_sha256") == model.weights_sha256),
        key=lambda m: str(m.get("member_id")),
    )
    if not matches:
        raise _mismatch(
            "The registered weights are not a frozen member of the evaluated access set; nothing was written."
        )
    member = matches[0]
    card_model = _mapping(model.card.get("model"))
    if card_model.get("weights_sha256") != model.weights_sha256 or card_model.get("weights_sha256_prefix") not in (
        None, model.weights_sha256[:12],
    ):
        raise _mismatch("The registered card is bound to other weights than the registered checkpoint.")
    entry = _mapping(_mapping(run.latest["metrics.json"].get("members")).get(member["member_id"]))
    if not entry or entry.get("weights_sha256_prefix") != model.weights_sha256[:12]:
        raise _mismatch("The run's metrics hold no result of the registered weights for this member.")
    return member


# --------------------------------------------------------------------------- the block
def _leaf(entry: Any) -> dict[str, Any]:
    entry = _mapping(entry)
    return {"value": entry.get("value"), "ci95": entry.get("ci95"), "reason": entry.get("reason")}


def _attention_summary(run: RunFiles, member: Mapping[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
    """``(summary for held_out_card_block, reason when none)`` of the attention checks for this member's variant.

    The summary names the weights prefix of the access-set member the checks actually ran on (``by_variant[V].member_id``),
    which ``held_out_card_block`` compares with the registered weights: attention of another weights file is never attached.
    """
    payload = run.attention
    if payload is None:
        return None, None  # the block's own "attention checks were not run" reason
    variant = str(member.get("variant_id"))
    randomisation = _mapping(_mapping(payload.get("randomisation")).get("by_variant")).get(variant)
    deletion = _mapping(_mapping(payload.get("deletion")).get("by_variant")).get(variant)
    if not isinstance(randomisation, dict) or not isinstance(deletion, dict):
        shown = ", ".join(str(v) for v in payload.get("variants") or []) or "no variant"
        return None, f"attention checks were not run for {variant} (they ran for {shown})"
    by_id = {m.get("member_id"): m for m in run.access_set["members"] if isinstance(m, dict)}
    ran_on = _mapping(by_id.get(randomisation.get("member_id")))
    flag_stage = _mapping(randomisation.get("flag")).get("stage")
    levels = _mapping(_mapping(payload.get("randomisation")).get("levels"))
    expected_stage = HELD_OUT_RANDOMISATION_LEVELS[HELD_OUT_RANDOMISATION_FLAG_LEVEL]
    if dict(levels) != HELD_OUT_RANDOMISATION_LEVELS or flag_stage != expected_stage:
        raise _card_invalid(
            f"The attention file's randomisation levels or flag stage are not the pre-registered ones "
            f"(expected levels {HELD_OUT_RANDOMISATION_LEVELS}, flag stage {expected_stage!r}); nothing was written."
        )
    stage = next((s for s in randomisation.get("stages") or [] if isinstance(s, dict) and s.get("stage") == flag_stage), None)
    rho = {"value": stage.get("median"), "ci95": stage.get("ci95"), "reason": stage.get("reason")} if stage else None
    per_q = next((q for q in deletion.get("per_q") or [] if isinstance(q, dict) and q.get("q") == DELETION_Q), None)
    drop = {"value": per_q.get("mean_diff"), "ci95": per_q.get("ci95"), "reason": per_q.get("reason")} if per_q else None
    stability = _mapping(payload.get("stability"))
    fold = _mapping(_mapping(stability.get("fold")).get(variant))
    fold_rho = _mapping(fold.get("frozen_vs_fold")).get("rho")
    if fold_rho is not None:
        fold_leaf: dict[str, Any] = {"value": _mapping(fold_rho).get("median"), "ci95": _mapping(fold_rho).get("ci95"),
                                     "reason": _mapping(fold_rho).get("reason")}
    else:
        fold_leaf = {"value": None, "ci95": None, "reason": str(stability.get("fold_reason") or "fold stability was not computed")}
    uv_stage_name = HELD_OUT_RANDOMISATION_LEVELS["attention_head"]
    uv_stage = next((s for s in randomisation.get("stages") or [] if isinstance(s, dict) and s.get("stage") == uv_stage_name), None)
    if uv_stage is not None:
        uv_leaf: dict[str, Any] = {"value": uv_stage.get("median"), "ci95": uv_stage.get("ci95"), "reason": uv_stage.get("reason")}
    else:
        uv_leaf = {"value": None, "ci95": None, "reason": f"the {uv_stage_name} stage was not run for {variant}"}
    caveats = [str(c) for c in payload.get("caveats") or []]
    note = (
        "both randomisation rho values (the pre-registered encoder_and_head level and the attention_head level) and the "
        "fold-stability rho are medians over slides, with the 95 % patient-cluster bootstrap interval of the "
        f"per-slide mean; the deletion value is the mean probability drop of top-attended minus random removal at {DELETION_Q} % of patches"
    )
    return {
        "member_weights_sha256_prefix": str(ran_on.get("weights_sha256") or "")[:12],
        "randomisation_median_rho": rho if rho is not None else {"value": None, "ci95": None, "reason": "no flagged stage"},
        "deletion_d_q10": drop if drop is not None else {"value": None, "ci95": None, "reason": f"q = {DELETION_Q} was not run"},
        "fold_stability_median_rho": fold_leaf,
        "caveat": "; ".join([*caveats, note]),
        "randomisation_stage": flag_stage,
        "randomisation_level": HELD_OUT_RANDOMISATION_FLAG_LEVEL,
        "attention_uv_median_rho": uv_leaf,
        "attention_uv_level": "attention_head",
    }, None


def shortcut_triggered(run: RunFiles, member: Mapping[str, Any], entry: Mapping[str, Any]) -> bool:
    """True when the member's held-out ROC-AUC trips the D-21 review: ``cv_vs_test.json`` says so for its variant (or, for the
    deployed member, at the top level), or the deployed member's own value is strictly above the threshold."""
    cv_vs_test = run.latest["cv_vs_test.json"]
    variant_entry = _mapping(_mapping(cv_vs_test.get("variants")).get(str(member.get("variant_id"))))
    deployed = bool(member.get("deployed"))
    value = _mapping(entry.get("roc_auc")).get("value")
    above = isinstance(value, (int, float)) and not isinstance(value, bool) and value > SHORTCUT_AUC
    return bool(
        variant_entry.get("shortcut_review_required") is True
        or (deployed and cv_vs_test.get("shortcut_review_required") is True)
        or (deployed and above)
    )


def build_block(run: RunFiles, model: RegisteredModel, member: Mapping[str, Any], note: str | None) -> dict[str, Any]:
    """The ``held_out_test`` block of this member (16-12 ``held_out_card_block``); a failure is exit 7."""
    member_id = str(member["member_id"])
    metrics_file, calibration_file = run.latest["metrics.json"], run.latest["calibration.json"]
    entry = _mapping(_mapping(metrics_file.get("members")).get(member_id))
    calibration = _mapping(_mapping(calibration_file.get("members")).get(member_id))
    if not calibration:
        raise _mismatch("The run's calibration holds no result of the registered weights for this member.")
    attention, attention_reason = _attention_summary(run, member)
    access = {
        "test_access_count": run.access_count,
        "rerun_count": run.rerun_count,
        "evaluated_at": run.record.get("acquired_at"),
        "test_run_id": run.run_id,
        "subject_sha256": run.manifest.get("subject_sha256"),
        "lock_file_sha256_after": run.manifest.get("lock_file_sha256_after") or run.record.get("lock_file_sha256_after"),
    }
    n = {
        "n_patients": metrics_file.get("n_patients"),
        "n_slides": entry.get("n_slides"),
        "n_institutions": metrics_file.get("n_institutions"),
        "class_counts": {name: _mapping(block).get("support") for name, block in _mapping(entry.get("per_class")).items()},
    }
    try:
        block = heldout.held_out_card_block(
            entry, calibration, attention, access, n,
            member_id=member_id, member_weights_sha256_prefix=model.weights_sha256[:12], shortcut_review_note=note,
        )
    except (ValueError, KeyError, TypeError) as exc:
        raise _card_invalid(f"The held-out block could not be built from the run files: {str(exc)[:300]}") from None
    if attention_reason is not None:
        block["attention_checks_reason"] = attention_reason
    return block


def _refuse_older_evaluation(card: Mapping[str, Any], block: Mapping[str, Any]) -> None:
    """A card that already records a later evaluation is never rewritten with an earlier one (WR-01, exit 7).

    Later means a higher ``test_access_count`` or a later ``evaluated_at`` (both ISO-8601 UTC, so they compare as text).
    The same evaluation applied again is allowed.
    """
    existing = card.get("held_out_test")
    if not isinstance(existing, Mapping) or existing.get("status") != "evaluated":
        return
    old_count, new_count = existing.get("test_access_count"), block.get("test_access_count")
    old_at, new_at = existing.get("evaluated_at"), block.get("evaluated_at")
    if (_is_count(old_count) and _is_count(new_count) and old_count > new_count) or (
        isinstance(old_at, str) and isinstance(new_at, str) and old_at > new_at
    ):
        raise _card_invalid(
            f"The card already records a later evaluation (test accessed {old_count} time(s), evaluated at {old_at}); "
            "it is never replaced by an earlier one. Nothing was written."
        )


def build_card(run: RunFiles, model: RegisteredModel, member: Mapping[str, Any], note: str | None) -> dict[str, Any]:
    """The new card (``apply_held_out_results`` over the current one), validated against the checkpoint contract; exit 7 otherwise."""
    entry = _mapping(_mapping(run.latest["metrics.json"].get("members")).get(str(member["member_id"])))
    if note is None and shortcut_triggered(run, member, entry):
        raise UpdateError(
            "shortcut_review_note_required",
            f"Shortcut review required: the deployed member's held-out ROC-AUC is above {SHORTCUT_AUC}. Review the scanner and "
            "magnification x class tables, the probes and the strata of the run REPORT.md, then rerun with "
            "--shortcut-review-note \"...\".",
        )
    block = build_block(run, model, member, note)
    _refuse_older_evaluation(model.card, block)
    try:
        card = apply_held_out_results(model.card, block)
    except (ValueError, KeyError, TypeError) as exc:
        raise _card_invalid(f"The held-out block could not be applied: {str(exc)[:300]}") from None
    errors = validate_model_card(card, contract=model.contract)
    if errors:
        raise _card_invalid("The resulting card is invalid; nothing was written: " + "; ".join(errors[:8]))
    return card


# --------------------------------------------------------------------------- writing
def _fingerprint(model: RegisteredModel) -> tuple[str, str]:
    """``(checkpoint.json sha256, weights sha256)`` read from disk now (T-16-79)."""
    return (
        _file_sha256(model.directory / CHECKPOINT_JSON),
        _file_sha256(model.directory / str(model.contract.weights_file)),
    )


def _write_text_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp-{uuid.uuid4().hex[:8]}")
    try:
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def write_card(run_dir: Path, model: RegisteredModel, card: dict[str, Any]) -> tuple[Path, Path]:
    """Validate on a sibling temporary model directory, write the before and after copies, then replace ``model_card.json``.

    The temporary directory is a sibling of the model directory (same filesystem) holding a copy of ``checkpoint.json`` and
    the new card; ``load_model_card`` must accept it (exit 7 otherwise, the registered card untouched). The before copy is
    written only when absent, so it stays the card before the first update of this run. Returns ``(before, after)``.
    """
    text = json.dumps(card, indent=2, allow_nan=False) + "\n"
    before_fingerprint = _fingerprint(model)
    tmp = model.directory.parent / f".{model.model_id}.card-tmp-{uuid.uuid4().hex[:8]}"
    cards_dir = run_dir / CARDS_DIR
    before_path = cards_dir / f"{model.model_id}.before.json"
    after_path = cards_dir / f"{model.model_id}.after.json"
    wrote_before = wrote_after = False
    try:
        tmp.mkdir()
        shutil.copyfile(model.directory / CHECKPOINT_JSON, tmp / CHECKPOINT_JSON)
        (tmp / MODEL_CARD_FILE).write_text(text, encoding="utf-8")
        if load_model_card(tmp) is None:
            raise _card_invalid("The new card does not load next to its checkpoint; nothing was written.")
        if not before_path.exists():
            _write_text_atomic(before_path, json.dumps(model.card, indent=2, allow_nan=False) + "\n")
            wrote_before = True
        _write_text_atomic(after_path, text)
        wrote_after = True
        os.replace(tmp / MODEL_CARD_FILE, model.directory / MODEL_CARD_FILE)
    except OSError:
        if wrote_after:
            after_path.unlink(missing_ok=True)
        if wrote_before:
            before_path.unlink(missing_ok=True)
        raise _card_invalid("The card could not be written; the registered card is unchanged.") from None
    except BaseException:
        if wrote_after:
            after_path.unlink(missing_ok=True)
        if wrote_before:
            before_path.unlink(missing_ok=True)
        raise
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if _fingerprint(model) != before_fingerprint:
        raise _mismatch("checkpoint.json or the weights changed during the update; this must never happen.")
    return before_path, after_path


# --------------------------------------------------------------------------- CLI
def _run(args: argparse.Namespace) -> tuple[int, int | None]:
    run_dir = resolve_run_dir(args.run_dir)
    note = (args.shortcut_review_note or "").strip() or None
    model = load_registered_model(args.model_id)
    manifest = _load_manifest(run_dir)
    run = load_run_files(run_dir, manifest)
    member = bind_member(run, model)
    card = build_card(run, model, member, note)
    summary: dict[str, Any] = {
        "dry_run": bool(args.dry_run),
        "run_id": run.run_id,
        "model_id": model.model_id,
        "member_id": member["member_id"],
        "variant_id": member.get("variant_id"),
        "weights_sha256_prefix": model.weights_sha256[:12],
        "schema": card["schema"],
        "test_access_count": run.access_count,
        "rerun_count": run.rerun_count,
        "attention_checks": card["held_out_test"].get("attention_checks") is not None,
    }
    if args.dry_run:
        # Nothing is created: no temporary directory, no copy. The card passed validate_model_card (privacy scan included).
        print(json.dumps({**summary, "card": card}, indent=2, allow_nan=False))
        return EXIT_OK, run.access_count
    before, after = write_card(run_dir, model, card)
    print(json.dumps(
        {**summary, "before": relative_to_repo(before), "after": relative_to_repo(after), "run_dir": relative_to_repo(run_dir)},
        indent=2, allow_nan=False,
    ))
    return EXIT_OK, run.access_count


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run-dir", required=True, metavar="RUN", help="a run id or a direct child of the experiments runs dir")
    ap.add_argument("--model-id", required=True, metavar="ID", help="a registered model of the models directory (WSI_MODELS_DIR)")
    ap.add_argument(
        "--shortcut-review-note", default=None, metavar="TEXT",
        help="required when the deployed member's held-out ROC-AUC is above 0.95; stored in the block's shortcut_review",
    )
    ap.add_argument(
        "--dry-run", action="store_true", help="run every check, print the card that would be written as JSON and write nothing"
    )
    return ap


def _emit(error: UpdateError) -> int:
    print(json.dumps(error.payload()), file=sys.stderr)
    return error.code


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        code, count = _run(args)
    except UpdateError as exc:
        return _emit(exc)
    except RunDirError as exc:
        return _emit(UpdateError("run_dir_outside_runs", str(exc)))
    except PathConfigError as exc:
        return _emit(UpdateError("config_invalid", str(exc)))
    if count is not None:
        print(access_count_line(count))
    return code


if __name__ == "__main__":
    sys.exit(main())
