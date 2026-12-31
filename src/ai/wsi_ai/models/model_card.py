"""Model card ``model-card/1.0``, ``/1.1`` and ``/1.2``: build, validate and safely load (D-30, D-37, D-33, R-29, R-30; no PyTorch import).

A model card is the public, human-readable description of one registered checkpoint. It sits next to
``checkpoint.json`` as ``model_card.json`` and is bound to that checkpoint by ``weights_sha256``: a card
whose weights hash differs from the checkpoint's is never shown (:func:`load_model_card` returns ``None``).

Honesty rules enforced here (R-29, REPORT-UI 3.2):

* the card speaks of *model confidence* and *model-selection estimates* only, never of disease probability,
  severity, diagnosis or detection;
* ``held_out_test`` says "not yet evaluated" until Phase 16 evaluates the frozen test set, then carries the evaluated
  block of ``model-card/1.2`` (:func:`apply_held_out_results`);
* a trained card needs the cross-validation estimate, the calibration block and the refit block, so a fold
  checkpoint cannot be registered with a card;
* the whole card passes ``wsi_ai.privacy.scan_public_payload`` with ``forbid_internal_ids=True``; URLs and
  DOIs are allowed only in the acknowledgement, attribution and GDC citation fields.

``model-card/1.1`` (Phase 9, D-37) is the dual-path card: it adds the encoder licences, the licence notice, the
ablation and deployment blocks and the fusion name; it is emitted when an ablation or deployment block is given or
the architecture is ``dual_path_abmil``, and the Phase 7 1.0 card is otherwise unchanged.

``model-card/1.2`` (Phase 16, D-33) is additive: it is the schema of a card whose top-level ``held_out_test`` block
holds the evaluated held-out result. It is never emitted by :func:`build_model_card` (a card is never rebuilt after the
unlock: the run manifests would refuse it); :func:`apply_held_out_results` moves an existing 1.0 or 1.1 card to 1.2.
The 1.1 rules (licences, encoder count, ablation, deployment) apply to a 1.2 card that is dual-path or carries the 1.1
blocks, so a 1.2 dual-path card still loads; a Phase 7 1.0 card moved to 1.2 keeps its 1.0 shape. The validator
ignores unknown keys, so later schema versions stay readable.
"""

from __future__ import annotations

import copy
import hashlib
import json
import math
import re
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from wsi_ai import privacy
from wsi_ai.evaluation import wording
from wsi_ai.evaluation.refit_rule import WEIGHTS_FINAL_EPOCH
from wsi_ai.models.checkpoint import (
    CHECKPOINT_JSON,
    CheckpointContract,
    CheckpointError,
    read_contract,
)

MODEL_CARD_SCHEMA = "model-card/1.0"
MODEL_CARD_SCHEMA_1_1 = "model-card/1.1"
MODEL_CARD_SCHEMA_1_2 = "model-card/1.2"
MODEL_CARD_FILE = "model_card.json"
HELD_OUT_NOT_EVALUATED = "Held-out test: not yet evaluated"
HELD_OUT_NOT_EVALUATED_STATUS = "not_yet_evaluated"
HELD_OUT_EVALUATED_STATUS = "evaluated"
#: ``held_out_test.test_run_id`` of an evaluated block (``<YYYYMMDD>-<HHMM>_heldout_<8 hex>``); match with ``fullmatch``.
HELD_OUT_RUN_ID_PATTERN = re.compile(r"\d{8}-\d{4}_heldout_[0-9a-f]{8}")
#: The pre-registered randomisation levels of the held-out attention checks and the cascade stage that produces each
#: (D-10, D-23; the frozen plan's ``attention.randomisation.levels``). ``attention_head`` is descriptive.
HELD_OUT_RANDOMISATION_LEVELS: dict[str, str] = {"attention_head": "attention_uv", "encoder_and_head": "instance_encoder"}
#: The level whose stage is the flagged one (the frozen plan's ``attention.randomisation.flag_level``, D-10, D-23).
HELD_OUT_RANDOMISATION_FLAG_LEVEL = "encoder_and_head"
SCOPE_STATEMENT_EN = (
    "This model only distinguishes LUAD from LUSC on H&E diagnostic slides. "
    "It will output one of these two for any slide, including normal lung, other tumour types, "
    "metastases or non-lung tissue."
)
#: The only fields that may carry URLs or DOIs (acknowledgement, attribution, GDC citation).
URL_FIELDS = ("acknowledgement", "attribution", "gdc_citation")

HONESTY_SYNTHETIC = "SYNTHETIC-TESTED"
HONESTY_TRAINED = "TRAINED-ON-REAL"
HONESTY_NOTE = "CV model-selection estimate; held-out test not yet evaluated"
_HONESTY_NOT_EVALUATED_CLAUSE = "held-out test not yet evaluated"
#: Replaces :data:`_HONESTY_NOT_EVALUATED_CLAUSE` once the held-out block is applied (the count lives in the block).
HELD_OUT_HONESTY_CLAUSE = "held-out estimate from a counted access to the site-disjoint test set"
#: Appended once to the limitations of a card with an evaluated held-out block (D-33).
HELD_OUT_LIMITATION = "held-out n≈30: wide CIs; cannot rank variants"
SYNTHETIC_HONESTY_NOTE = "Synthetic test fixture with random weights; its outputs carry no diagnostic meaning."
#: The documented V0 example of :func:`describe_architecture`; the card text itself is always derived from the contract.
ARCHITECTURE_DESCRIPTION = "resnet50_trunc_imagenet (frozen) → gated ABMIL (256/128, dropout 0.35) → linear head"
IMAGENET_ENCODER_NOTE = "ImageNet-pretrained, not a pathology foundation model"
#: Required on a 1.1 card whenever an encoder's weights need licence acceptance (the ConvNeXtV2 CC-BY-NC-4.0 weights).
LICENSE_NOTICE_NC = "Non-commercial use only (ConvNeXtV2 weights CC-BY-NC-4.0)"


def _owkin_nc_notice_text() -> str:
    """The per-encoder Owkin notice, read from the encoder spec so it is never retyped."""
    from wsi_ai.features.encoder_specs import ENCODER_SPECS

    return ENCODER_SPECS["phikon_v2"].license


#: Required on a 1.1 card whose contract encoders are exactly ``[phikon_v2]`` (Owkin non-commercial licence).
LICENSE_NOTICE_OWKIN_NC = _owkin_nc_notice_text()
#: The only recorded inference override an experimental card may carry (D2 option (a)): the Mamba
#: reference scan for hosts without ``mamba_ssm``. Checkpoint bytes stay unchanged; the override is
#: applied by the registry at load, never silently.
EXPERIMENTAL_OVERRIDE_PATH = "mixer_config.scan_backend"
EXPERIMENTAL_OVERRIDE_VALUE = "reference"
EXPERIMENTAL_OVERRIDE_MIXER = "mamba"
#: The only ``deployment.selected_by`` value of a deployed card: the variant comes from the pre-registered protocol.
DEPLOYED_SELECTED_BY = "eval_protocol.deployed_variant"
#: ``deployment.selected_by`` of the ABMIL trained once on a fixed train/validation/test split and scored on that split's
#: test part (``experiments/register_fixed_split.py``). It has no cross-validation refit: ``fixed_split`` replaces it.
DEPLOYED_SELECTED_BY_FIXED_SPLIT = "fixed_split_comparison"
FIXED_SPLIT_VARIANT = "P1"
DEPLOYMENT_DEPLOYED = "deployed"
DEPLOYMENT_ABLATION_MEMBER = "ablation_member"
DEPLOYMENT_EXPERIMENTAL = "experimental"
_DEPLOYMENT_STATUSES = (DEPLOYMENT_DEPLOYED, DEPLOYMENT_ABLATION_MEMBER, DEPLOYMENT_EXPERIMENTAL)
DUAL_PATH_ARCHITECTURE = "dual_path_abmil"
#: Starts the limitation sentence that qualifies a final-epoch refit (see ``_limitations`` and ``card_refit_note``).
REFIT_LIMITATION_PREFIX = "The registered model was refit for a fixed "
BRIER_NOTE = (
    "Brier score: mean over slides of the summed squared class-probability error, halved for two classes "
    "(range 0 to 1), the convention of evaluation.metrics.brier_score."
)
DEFAULT_CV_J = 15

#: The nine D-30 limitations, in D-30 order.
LIMITATIONS = (
    "TCGA is a public research cohort, not a screening population.",
    "Only formalin-fixed paraffin-embedded (FFPE) diagnostic (DX) slides were used.",
    "The encoder is ImageNet-pretrained, not a pathology foundation model.",
    "There is no external test set, so generalisation to other sites and scanners is unknown.",
    "Site and scanner effects may influence the model output.",
    "Attention shows where the model weighted patches; it is not an explanation of the model output.",
    "The learning rate was chosen on repeat 0 of the cross-validation.",
    "Transferring the temperature from cross-validation logits to the refit model is an approximation.",
    "The model outputs LUAD or LUSC for any slide, including non-lung tissue and other tumour types.",
)
_IMAGENET_LIMITATION = "The encoder is ImageNet-pretrained, not a pathology foundation model."
_LR_REPEAT0_LIMITATION = "The learning rate was chosen on repeat 0 of the cross-validation."
#: Phase 19/20 context-MIL models share one learning rate bound by the P1-cls repeat-0 pilot (ADR-75).
_CONTEXT_MIL_LR_LIMITATION = (
    "The learning rate (1e-4) was bound once by the shared P1-cls repeat-0 pilot (ADR-75) and reused for this model, "
    "not tuned for it."
)
_TEMPERATURE_TRANSFER_LIMITATION = (
    "Transferring the temperature from cross-validation logits to the refit model is an approximation."
)
SYNTHETIC_LIMITATIONS = (
    "Synthetic test fixture with randomly initialised weights; its outputs carry no diagnostic meaning.",
)

_SHA256_HEX = re.compile(r"[0-9a-f]{64}")
_SHA256_PREFIX_HEX = re.compile(r"[0-9a-f]{12}")
#: The phrase a held-out text must never carry once the test was accessed more than once (counts come from the label).
_ONCE_PHRASE = re.compile(r"evaluated\s+once", re.IGNORECASE)
#: Hash-prefix fields of an evaluated block; only 12-hex prefixes may appear in a card (10 D-38: no 64-hex string).
_HELD_OUT_PREFIX_FIELDS = ("subject_sha256_prefix", "lock_file_sha256_after_prefix", "member_weights_sha256_prefix")
_VARIANT = re.compile(r"V[0-9]+")
_VALID_HELD_OUT = (HELD_OUT_NOT_EVALUATED_STATUS, HELD_OUT_EVALUATED_STATUS)
_VALID_HONESTY = (HONESTY_SYNTHETIC, HONESTY_TRAINED)


# --------------------------------------------------------------------------- builders
def _utc_now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _mapping(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _manifest_sha256(manifest: Mapping[str, Any]) -> str:
    """Digest of a run manifest's canonical JSON (sorted keys, compact separators)."""
    blob = json.dumps(manifest, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()


def _encoders_block(contract: CheckpointContract, *, v11: bool = False) -> list[dict[str, Any]]:
    """The card's ``encoders[]``; ``v11`` adds ``license_id`` and ``license_requires_acceptance`` (1.0 output is unchanged)."""
    from wsi_ai.features.encoder_specs import ENCODER_SPECS

    out: list[dict[str, Any]] = []
    for entry in contract.encoders or []:
        spec = ENCODER_SPECS.get(entry.get("encoder_id"))
        item: dict[str, Any] = {
            "role": entry.get("role"),
            "encoder_id": entry.get("encoder_id"),
            "encoder_version": entry.get("encoder_version"),
            "display_name": spec.display_name if spec is not None else entry.get("encoder_id"),
            "license": spec.license if spec is not None else entry.get("license"),
        }
        if v11:
            item["license_id"] = spec.license_id if spec is not None else None
            item["license_requires_acceptance"] = bool(spec.license_requires_acceptance) if spec is not None else False
        item["category"] = spec.category if spec is not None else None
        item["note"] = IMAGENET_ENCODER_NOTE if spec is not None and spec.pretraining_domain == "natural_images" else None
        out.append(item)
    return out


#: encoder id -> (short name, pretraining tag) for the two dual-path encoders; any other id is described by its id alone.
_DUAL_PATH_ENCODER_LABELS = {
    "convnextv2_tiny_in22k_imagenet": ("ConvNeXtV2-T", "ImageNet-22k→1k"),
    "swin_tiny_in22k_imagenet": ("Swin-T", "ImageNet-22k→1k"),
}


def _abmil_head(config: Mapping[str, Any]) -> str:
    """``gated ABMIL (256/128, dropout 0.35)``: only values the contract records are described (07-27)."""
    gated = "gated " if config.get("gated") else ""
    # Only values the contract records are described; a missing one is omitted, never defaulted or printed as None.
    hidden, attention, dropout = (config.get(key) for key in ("hidden_dim", "attention_dim", "dropout"))
    details: list[str] = []
    if hidden is not None and attention is not None:
        details.append(f"{hidden}/{attention}")
    elif hidden is not None:
        details.append(f"hidden {hidden}")
    elif attention is not None:
        details.append(f"attention {attention}")
    if dropout is not None:
        numeric = isinstance(dropout, (int, float)) and not isinstance(dropout, bool)
        details.append(f"dropout {dropout:g}" if numeric else f"dropout {dropout}")
    shape = f" ({', '.join(details)})" if details else ""
    return f"{gated}ABMIL{shape}"


def _describe_dual_path(contract: CheckpointContract) -> str:
    """The dual-path line, derived only from ``model_config`` and the encoder ids (D-37, R-29)."""
    config = _mapping(contract.model_config)
    names: list[str] = []
    tags: list[str] = []
    for entry in contract.encoders or []:
        encoder_id = entry.get("encoder_id")
        label = _DUAL_PATH_ENCODER_LABELS.get(encoder_id)
        names.append(label[0] if label is not None else str(encoder_id))
        if label is not None and label[1] not in tags:
            tags.append(label[1])
    frozen = ", ".join(["frozen", *tags])
    roles = config.get("branch_roles")
    branches = len(roles) if isinstance(roles, (list, tuple)) else len(names)
    align = config.get("align_dim")
    norm = "LN/" if config.get("input_norm") == "layernorm" else ""
    stage = f"per-patch {norm}align" + (f" {align}" if align is not None else "")
    fusion, reduction = config.get("fusion"), config.get("ca_reduction")
    ratio = f" (r={reduction})" if reduction is not None else ""
    suffix = ""
    if branches >= 2:
        suffix = {
            "concat": " + concatenation",
            "concat_channel_attention": f" + SE channel attention{ratio}",
            "concat_residual_mlp": f" + residual MLP{ratio}",
            "late_channel_attention": f" + late SE channel attention{ratio}",
        }.get(fusion, "")
    return f"{' + '.join(names)} ({frozen}) → {stage}{suffix} → {_abmil_head(config)} → linear head"


def describe_architecture(contract: CheckpointContract) -> str:
    """One line describing the checkpoint's encoders and head, derived from the contract (WR-06, D-30, D-37).

    For V0: ``resnet50_trunc_imagenet (frozen) → gated ABMIL (256/128, dropout 0.35) → linear head``.
    For the dual-path V4: ``ConvNeXtV2-T + Swin-T (frozen, ImageNet-22k→1k) → per-patch LN/align 256 + SE channel
    attention (r=16) → gated ABMIL (256/128, dropout 0.35) → linear head``.
    """
    if contract.architecture == DUAL_PATH_ARCHITECTURE:
        return _describe_dual_path(contract)
    encoders = " + ".join(str(entry.get("encoder_id")) for entry in contract.encoders or [])
    if contract.architecture != "abmil":
        return f"{encoders} (frozen) → {contract.architecture}"
    return f"{encoders} (frozen) → {_abmil_head(_mapping(contract.model_config))} → linear head"


def _is_variant(value: Any) -> bool:
    return isinstance(value, str) and _VARIANT.fullmatch(value) is not None


def _limitations(contract: CheckpointContract, encoders: list[dict[str, Any]]) -> list[str]:
    """The D-30 limitations in order; the ImageNet item only for ImageNet encoders, plus the refit-rule item."""
    all_imagenet = bool(encoders) and all(entry.get("note") == IMAGENET_ENCODER_NOTE for entry in encoders)
    refit = _mapping(_mapping(contract.training).get("refit"))
    refit_item = None
    if refit.get("weights") == WEIGHTS_FINAL_EPOCH:
        epochs = refit.get("epochs")
        if not _is_count(epochs) or epochs < 1:
            raise ValueError("Invalid model card: training.refit.epochs must be a positive integer for final_epoch weights.")
        refit_item = (
            f"{REFIT_LIMITATION_PREFIX}{epochs} epochs on the whole development set and keeps "
            "its final weights (protocol v3); the cross-validation estimate comes from early-stopped fold models, "
            "so it describes the training procedure, not this exact model."
        )
    out: list[str] = []
    for item in LIMITATIONS:
        if item == _IMAGENET_LIMITATION and not all_imagenet:
            continue
        if item == _LR_REPEAT0_LIMITATION and contract.architecture == "context_mil":
            out.append(_CONTEXT_MIL_LR_LIMITATION)
            continue
        if item == _TEMPERATURE_TRANSFER_LIMITATION and refit_item is not None:
            out.append(refit_item)
        out.append(item)
    return out


def _model_block(
    contract: CheckpointContract,
    contract_sha256: str,
    created_at: str | None,
    variant: str | None,
    *,
    v11: bool = False,
) -> dict[str, Any]:
    if not (isinstance(contract.weights_sha256, str) and _SHA256_HEX.fullmatch(contract.weights_sha256)):
        raise ValueError("The contract has no weights_sha256; save the checkpoint before building its card.")
    block = {
        "model_id": contract.model_id,
        "model_version": contract.model_version,
        "created_at": created_at or _utc_now(),
        "weights_sha256": contract.weights_sha256,
        "weights_sha256_prefix": contract.weights_sha256[:12],
        "contract_sha256": contract_sha256,
        "variant": variant,
        "architecture": contract.architecture,
        "architecture_description": describe_architecture(contract),
    }
    if v11:
        block["fusion"] = _contract_fusion(contract)
    return block


def _contract_fusion(contract: CheckpointContract) -> str | None:
    """The fusion name of a dual-path contract (``None`` for the single-encoder ABMIL)."""
    if contract.architecture != DUAL_PATH_ARCHITECTURE:
        return None
    fusion = _mapping(contract.model_config).get("fusion")
    return fusion if isinstance(fusion, str) else None


def _is_dual_path(contract: CheckpointContract | None) -> bool:
    return contract is not None and contract.architecture == DUAL_PATH_ARCHITECTURE


def _required_license_notice(
    entries: list[Any], derived: list[dict[str, Any]] | None
) -> str | None:
    """Which licence notice a 1.1 card must carry, or ``None`` when no encoder requires acceptance.

    The reference list is the contract-derived one when a contract is given (the M1 rule keys on the
    contract's encoders): exactly ``[phikon_v2]`` needs the Owkin notice, anything else the ConvNeXtV2 one.
    """
    reference = derived if derived is not None else [entry for entry in entries if isinstance(entry, dict)]
    if not any(isinstance(entry, dict) and entry.get("license_requires_acceptance") is True for entry in reference):
        return None
    if [entry.get("encoder_id") for entry in reference if isinstance(entry, dict)] == ["phikon_v2"]:
        return LICENSE_NOTICE_OWKIN_NC
    return LICENSE_NOTICE_NC


def _is_count(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _run_honesty_levels(cv_manifest: Mapping[str, Any], refit_manifest: Mapping[str, Any]) -> dict[str, str | None]:
    """The honesty level each run manifest records (``None`` when it records none), as ``{cv, refit}`` (CR-01)."""
    levels: dict[str, str | None] = {}
    for name, manifest in (("cv", cv_manifest), ("refit", refit_manifest)):
        level = _mapping(manifest).get("honesty_level")
        levels[name] = level if isinstance(level, str) else None
    return levels


def _runs_are_trained(levels: Mapping[str, Any]) -> bool:
    return levels.get("cv") == HONESTY_TRAINED and levels.get("refit") == HONESTY_TRAINED


def _test_access_problems(manifests: Mapping[str, Mapping[str, Any]]) -> list[str]:
    """Why a run manifest cannot back a "not yet evaluated" card (CR-01, D-03(f)); empty = no access recorded."""
    problems: list[str] = []
    for name, manifest in manifests.items():
        manifest = _mapping(manifest)
        count = manifest.get("test_access_count")
        if not _is_count(count):
            problems.append(f"the {name} manifest has no integer test_access_count")
        elif count != 0:
            problems.append(f"the {name} manifest records test_access_count {count}")
        lock_after = _mapping(manifest.get("test_lock")).get("access_count_after", 0)
        if not _is_count(lock_after):
            problems.append(f"the {name} manifest has a non-integer test_lock.access_count_after")
        elif lock_after != 0:
            problems.append(f"the {name} manifest records test_lock.access_count_after {lock_after}")
    return problems


def _held_out_block(*manifests: Mapping[str, Any]) -> dict[str, Any]:
    counts = [m.get("test_access_count", 0) for m in manifests if isinstance(m, Mapping)]
    return {
        "status": HELD_OUT_NOT_EVALUATED_STATUS,
        "text": HELD_OUT_NOT_EVALUATED,
        "test_access_count": max((c for c in counts if _is_count(c)), default=0),
    }


def _metric_text(block: Mapping[str, Any], key: str, where: str) -> str:
    value = block.get(key)
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"The calibration numbers are incomplete: {where}.{key} is missing.")
    return f"{value:.3f}"


def calibration_qualification(temperature: Mapping[str, Any]) -> str:
    """The sentence that qualifies "calibrated", generated from ``temperature.json`` (no number hard-coded).

    States the cross-fitted before/after Brier, ECE (5 equal-mass bins) and NLL with three decimals and that the
    temperature comes from the CV fold models and is applied to a different (refit) model (D-21, D-30).
    """
    before, after = _mapping(temperature.get("before")), _mapping(temperature.get("after_crossfit"))
    parts = []
    for label, key in (("Brier", "brier"), ("ECE (5 equal-mass bins)", "ece_em5"), ("NLL", "nll")):
        parts.append(f"{label} {_metric_text(before, key, 'before')} before and {_metric_text(after, key, 'after_crossfit')} after")
    return (
        "Temperature scaling was fitted on pooled out-of-fold logits of the cross-validation fold models. "
        "Cross-fitted on those predictions it changed " + ", ".join(parts) + " (lower is better). "
        "The temperature is applied to a different (refit) model, so it is an approximation, not a measured "
        "property of the registered model."
    )


def _training_data_block(task: Any) -> tuple[dict[str, Any], dict[str, Any]]:
    """``(training_data, public_summary)`` from the Phase 6 allowlist projection (C-08)."""
    from wsi_ai.datasets.tcga_nsclc import public_dataset_summary

    summary = public_dataset_summary(task)
    counts = _mapping(summary.get("counts"))
    institutions = counts.get("institutions")
    n_institutions = institutions.get("selected") if isinstance(institutions, dict) else institutions
    block = {
        "dataset": summary.get("name"),
        "cohort_id": summary.get("cohort_id"),
        "source": summary.get("source"),
        "gdc_data_release": summary.get("gdc_data_release"),
        "label_source": summary.get("label_source"),
        "n_patients": copy.deepcopy(counts.get("per_class")),
        "n_slides": counts.get("slides"),
        "n_institutions": n_institutions,
        "label_csv_sha256": summary.get("label_csv_sha256"),
        "selection_manifest_sha256": summary.get("selection_manifest_sha256"),
        "acknowledgement": summary.get("acknowledgement"),
        "attribution": summary.get("attribution"),
        "gdc_citation": summary.get("gdc_citation"),
    }
    return block, summary


def build_model_card(
    contract: CheckpointContract,
    *,
    cv_summary: Mapping[str, Any],
    calibration: Mapping[str, Any],
    bias: Mapping[str, Any],
    cv_manifest: Mapping[str, Any],
    refit_manifest: Mapping[str, Any],
    task: Any,
    shortcut_note: str | None = None,
    contract_sha256: str,
    created_at: str | None = None,
    ablation: Mapping[str, Any] | None = None,
    deployment: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Assemble the D-30 card of a trained checkpoint and validate it before returning.

    ``contract_sha256`` is the sha256 of the registered ``checkpoint.json`` bytes (supplied by
    ``register_model.py``); ``created_at`` defaults to now (UTC). Raises ``ValueError`` when the contract is
    not a trained, cross-validated, calibrated refit checkpoint or when the card fails validation.

    The schema is ``model-card/1.1`` when ``ablation`` or ``deployment`` is given or the architecture is
    ``dual_path_abmil`` (D-37); otherwise the Phase 7 ``model-card/1.0`` card is produced unchanged.
    """
    if contract.is_synthetic:
        raise ValueError("build_model_card is for trained checkpoints; use build_synthetic_card for fixtures.")
    cv = _mapping(contract.training.get("cv"))
    refit = _mapping(contract.training.get("refit"))
    if not refit:
        raise ValueError("The contract has no training.refit block: a fold checkpoint cannot get a model card.")
    if not isinstance(contract.calibration, dict):
        raise ValueError("The contract has no calibration block: a model card needs a calibrated checkpoint.")  # noqa: TRY004

    roc_auc = _mapping(_mapping(cv_summary.get("metrics")).get("roc_auc"))
    n_folds, n_repeats = cv.get("n_folds"), cv.get("n_repeats")
    cv_j = n_folds * n_repeats if isinstance(n_folds, int) and isinstance(n_repeats, int) else DEFAULT_CV_J
    training_data, summary = _training_data_block(task)
    variant = _mapping(refit_manifest).get("variant")
    if not _is_variant(variant):
        raise ValueError("Invalid model card: the refit manifest variant must match ^V[0-9]+$ (e.g. 'V0').")
    problems = _test_access_problems({"CV": cv_manifest, "refit": refit_manifest})
    if problems:
        raise ValueError(
            "Invalid model card: a run recorded a held-out test access or no access count; " + "; ".join(problems)
        )
    temperature_block = _mapping(calibration)
    card_calibration = copy.deepcopy(contract.calibration)
    card_calibration["before"] = copy.deepcopy(temperature_block.get("before"))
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
    card_calibration["note"] = " ".join(part for part in (card_calibration.get("note"), BRIER_NOTE) if part)
    # 07-REVIEW CR-01: the card is only TRAINED-ON-REAL when both runs were; a run that records no level counts as not.
    run_levels = _run_honesty_levels(cv_manifest, refit_manifest)
    honesty, honesty_note = (
        (HONESTY_TRAINED, HONESTY_NOTE) if _runs_are_trained(run_levels) else (HONESTY_SYNTHETIC, SYNTHETIC_HONESTY_NOTE)
    )
    lr_selection = _mapping(cv.get("lr_selection"))
    git = _mapping(refit_manifest.get("git"))
    v11 = ablation is not None or deployment is not None or _is_dual_path(contract)
    encoders = _encoders_block(contract, v11=v11)

    card: dict[str, Any] = {
        "schema": MODEL_CARD_SCHEMA_1_1 if v11 else MODEL_CARD_SCHEMA,
        "model": _model_block(contract, contract_sha256, created_at, variant, v11=v11),
        "encoders": encoders,
        "task": {
            "task_id": contract.task.get("task_id"),
            "task_name": contract.task.get("task_name"),
            "class_names": contract.class_names,
            "class_display_names": copy.deepcopy(summary.get("class_display_names")),
            "vi_status": "UNVERIFIED",
            "scope_statement": {"en": SCOPE_STATEMENT_EN, "vi": None},
        },
        "training_data": training_data,
        "protocol": {
            "cv": copy.deepcopy(cv),
            "refit": copy.deepcopy(refit),
            "eval_protocol_sha256": cv.get("eval_protocol_sha256"),
            "cv_split_sha256": cv.get("cv_split_sha256"),
            "lr": {
                "value": lr_selection.get("learning_rate"),
                "selected_by": "pilot_g",
                "pilot_run_id": lr_selection.get("pilot_run_id"),
            },
        },
        "cv_estimate": {
            "metric": "roc_auc",
            "mean": roc_auc.get("mean"),
            "sd": roc_auc.get("sd"),
            "ci95": copy.deepcopy(roc_auc.get("ci95")),
            "ci_method": roc_auc.get("ci_method"),
            "J": cv_j,
            "label": "model-selection estimate",
        },
        "metrics": {
            "cv": copy.deepcopy(cv_summary.get("metrics")),
            "pooled_oof": copy.deepcopy(cv_summary.get("pooled_oof")),
        },
        "held_out_test": _held_out_block(cv_manifest, refit_manifest),
        "calibration": card_calibration,
        "confidence_bands": None,
        "bias_checks": copy.deepcopy(dict(bias)),
        "shortcut_review": {"triggered": True, "note": shortcut_note} if shortcut_note else None,
        "honesty_level": honesty,
        "honesty_note": honesty_note,
        "limitations": _limitations(contract, encoders),
        "provenance": {
            "git_commit": git.get("commit"),
            "git_dirty": git.get("dirty"),
            "software": copy.deepcopy(refit_manifest.get("software")),
            "pilot_run_id": lr_selection.get("pilot_run_id"),
            "cv_run_id": cv.get("cv_run_id") or cv_manifest.get("run_id"),
            "refit_run_id": refit_manifest.get("run_id"),
            "task_config_sha256": _mapping(refit_manifest.get("config")).get("sha256"),
            "run_manifest_sha256": _manifest_sha256(refit_manifest),
            "run_honesty_levels": run_levels,
        },
    }
    if v11:
        required = _required_license_notice(encoders, None)
        if required is not None:
            card["license_notice"] = required
        card["ablation"] = copy.deepcopy(dict(ablation)) if ablation is not None else None
        card["deployment"] = copy.deepcopy(dict(deployment)) if deployment is not None else None
    errors = validate_model_card(card, contract=contract)
    if errors:
        raise ValueError("Invalid model card: " + "; ".join(errors))
    return card


def build_synthetic_card(contract: CheckpointContract, *, contract_sha256: str) -> dict[str, Any]:
    """The minimal SYNTHETIC-TESTED card ``register_model.py --allow-synthetic`` writes (D-31)."""
    if not contract.is_synthetic:
        raise ValueError("build_synthetic_card is for synthetic test fixtures only.")
    v11 = _is_dual_path(contract)
    encoders = _encoders_block(contract, v11=v11)
    card: dict[str, Any] = {
        "schema": MODEL_CARD_SCHEMA_1_1 if v11 else MODEL_CARD_SCHEMA,
        "model": _model_block(contract, contract_sha256, None, None, v11=v11),
        "encoders": encoders,
        "task": {
            "task_id": contract.task.get("task_id"),
            "task_name": contract.task.get("task_name"),
            "class_names": contract.class_names,
            "class_display_names": None,
            "vi_status": "UNVERIFIED",
            "scope_statement": None,
        },
        "cv_estimate": None,
        "calibration": None,
        "confidence_bands": None,
        "held_out_test": _held_out_block(),
        "honesty_level": HONESTY_SYNTHETIC,
        "honesty_note": SYNTHETIC_HONESTY_NOTE,
        "limitations": list(SYNTHETIC_LIMITATIONS),
    }
    if v11:
        required = _required_license_notice(encoders, None)
        if required is not None:
            card["license_notice"] = required
    errors = validate_model_card(card, contract=contract)
    if errors:
        raise ValueError("Invalid model card: " + "; ".join(errors))
    return card


# --------------------------------------------------------------------------- validation
def validate_model_card(
    card: Any, *, contract: CheckpointContract | None = None, deployed_variant: str | None = None
) -> list[str]:
    """Every problem with ``card`` (empty list = valid); unknown keys are ignored (forward-compatible).

    ``deployed_variant`` is the variant the pre-registered protocol names (``eval_protocol.deployed_variant``): when
    given, a ``deployed`` card must be of exactly that variant. The 1.1 rules (licence notice, encoder count,
    ablation, deployment) apply to ``model-card/1.1`` cards only. Errors accumulate; nothing here raises.
    """
    if not isinstance(card, dict):
        return ["card must be a mapping."]
    errors: list[str] = []
    schema = card.get("schema")
    if not (isinstance(schema, str) and schema.startswith("model-card/1.")):
        errors.append("schema must start with 'model-card/1.'.")

    errors.extend(
        f"privacy: {finding.pointer or '(root)'}:{finding.kind}"
        for finding in privacy.scan_public_payload(card, url_fields=URL_FIELDS, forbid_internal_ids=True)
    )

    honesty = card.get("honesty_level")
    if honesty not in _VALID_HONESTY:
        errors.append(f"honesty_level must be one of {list(_VALID_HONESTY)}.")
    run_levels, run_level_errors = _recorded_run_levels(card)
    errors.extend(run_level_errors)
    if honesty == HONESTY_TRAINED and run_levels is not None and not _runs_are_trained(run_levels):
        errors.append(
            f"honesty_level {HONESTY_TRAINED} requires provenance.run_honesty_levels to record {HONESTY_TRAINED} "
            "for both the cv and the refit run (07-REVIEW CR-01)."
        )
    v11_rules = _carries_v11_rules(card, contract)
    if honesty == HONESTY_TRAINED and run_levels is None and v11_rules:
        errors.append(f"a {schema} {HONESTY_TRAINED} card requires provenance.run_honesty_levels.")
    if contract is not None:
        if contract.is_synthetic and honesty != HONESTY_SYNTHETIC:
            errors.append(f"a synthetic checkpoint requires honesty_level {HONESTY_SYNTHETIC}.")
        # A trained-provenance checkpoint may carry a synthetic card only when its recorded runs are not trained;
        # a card that records no runs (a Phase 7 V0 card) keeps the blanket refusal.
        runs_synthetic = run_levels is not None and not _runs_are_trained(run_levels)
        if not contract.is_synthetic and honesty == HONESTY_SYNTHETIC and not runs_synthetic:
            errors.append("a trained checkpoint cannot carry a SYNTHETIC-TESTED card unless its recorded runs are synthetic.")
    if honesty == HONESTY_TRAINED or (contract is not None and not contract.is_synthetic):
        errors.extend(_trained_requirements(card, contract))

    model = _mapping(card.get("model"))
    card_sha = model.get("weights_sha256")
    if not (isinstance(card_sha, str) and _SHA256_HEX.fullmatch(card_sha)):
        errors.append("model.weights_sha256 must be a 64-character lower-case hex digest.")
    elif contract is not None and card_sha != contract.weights_sha256:
        errors.append("model.weights_sha256 does not equal the checkpoint's weights_sha256.")
    prefix = model.get("weights_sha256_prefix")
    if isinstance(card_sha, str) and prefix is not None and prefix != card_sha[:12]:
        errors.append("model.weights_sha256_prefix does not match model.weights_sha256.")
    if contract is not None and model.get("model_id") != contract.model_id:
        errors.append("model.model_id does not equal the checkpoint's model_id.")
    if model.get("variant") is not None and not _is_variant(model.get("variant")):
        errors.append("model.variant must be null or match ^V[0-9]+$.")
    if contract is not None:
        if model.get("architecture") != contract.architecture:
            errors.append("model.architecture does not equal the checkpoint's architecture.")
        if model.get("architecture_description") != describe_architecture(contract):
            errors.append("model.architecture_description does not match the description derived from the checkpoint.")

    if v11_rules:
        errors.extend(_v11_errors(card, contract, deployed_variant))
    elif schema == MODEL_CARD_SCHEMA_1_2:
        errors.extend(_v12_plain_errors(card, contract))
    elif _is_dual_path(contract):
        errors.append(
            f"a dual-path checkpoint requires a {MODEL_CARD_SCHEMA_1_1} or {MODEL_CARD_SCHEMA_1_2} card "
            "(licences and encoder count)."
        )

    errors.extend(_held_out_errors(card.get("held_out_test"), card))
    limitations = card.get("limitations")
    if not (isinstance(limitations, list) and limitations and all(isinstance(x, str) for x in limitations)):
        errors.append("limitations must be a non-empty list of strings.")
    return errors


def _carries_v11_rules(card: Mapping[str, Any], contract: CheckpointContract | None) -> bool:
    """Whether the 1.1 rules (licences, encoder count, ablation, deployment, fusion, run levels) apply to ``card``.

    Always for ``model-card/1.1``. A ``model-card/1.2`` card is the same document with an evaluated held-out block, so
    the rules apply when it is dual-path or its encoder entries carry licence fields (it was a 1.1 card); a Phase 7
    1.0 card moved to 1.2 by :func:`apply_held_out_results` keeps its 1.0 shape and is not held to rules it was never
    built under (its provenance has no ``run_honesty_levels``), and unknown keys stay ignored.
    """
    schema = card.get("schema")
    if schema == MODEL_CARD_SCHEMA_1_1:
        return True
    if schema != MODEL_CARD_SCHEMA_1_2:
        return False
    if _is_dual_path(contract) or _mapping(card.get("model")).get("architecture") == DUAL_PATH_ARCHITECTURE:
        return True
    encoders = card.get("encoders")
    return isinstance(encoders, list) and any(
        isinstance(entry, dict) and "license_requires_acceptance" in entry for entry in encoders
    )


def _v12_plain_errors(card: Mapping[str, Any], contract: CheckpointContract | None) -> list[str]:
    """The rules of a 1.2 card that keeps its 1.0 shape: the licence notice (from the contract) and the fusion name."""
    errors: list[str] = []
    required = (
        _required_license_notice([], _encoders_block(contract, v11=True)) if contract is not None else None
    )
    if required is not None and card.get("license_notice") != required:
        errors.append(f"license_notice must be {required!r} while an encoder requires licence acceptance.")
    if contract is not None and _mapping(card.get("model")).get("fusion") != _contract_fusion(contract):
        errors.append("model.fusion does not equal the checkpoint's fusion.")
    return errors


# Branches per ablation variant, used when a dual-path card is checked without its contract.
_VARIANT_BRANCHES = {"V1": 1, "V2": 1, "V3": 2, "V4": 2, "V5": 2}


def _non_empty_str(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _expected_branch_count(card: Mapping[str, Any], contract: CheckpointContract | None) -> int | None:
    if contract is not None:
        roles = _mapping(contract.model_config).get("branch_roles")
        if isinstance(roles, (list, tuple)):
            return len(roles)
    return _VARIANT_BRANCHES.get(_mapping(card.get("model")).get("variant"))


def _v11_encoder_errors(card: Mapping[str, Any], contract: CheckpointContract | None) -> list[str]:
    encoders = card.get("encoders")
    errors: list[str] = []
    entries = encoders if isinstance(encoders, list) else []
    if not isinstance(encoders, list) or not all(isinstance(entry, dict) for entry in entries):
        return ["encoders must be a list of mappings."]
    for i, entry in enumerate(entries):
        if not isinstance(entry.get("license_requires_acceptance"), bool):
            errors.append(f"encoders[{i}].license_requires_acceptance must be a boolean.")
        if not _non_empty_str(entry.get("license")):
            errors.append(f"encoders[{i}].license must be a non-empty string.")
    derived = _encoders_block(contract, v11=True) if contract is not None else None
    required = _required_license_notice(entries, derived)
    if required is not None and card.get("license_notice") != required:
        errors.append(f"license_notice must be {required!r} while an encoder requires licence acceptance.")
    if derived is not None and entries != derived:
        errors.append("encoders do not match the encoders derived from the checkpoint contract.")
    if _mapping(card.get("model")).get("architecture") == DUAL_PATH_ARCHITECTURE or _is_dual_path(contract):
        expected = _expected_branch_count(card, contract)
        if expected is None and not entries:
            errors.append("a dual-path card needs at least one encoder entry, got 0.")
        elif expected is not None and len(entries) != expected:
            errors.append(
                f"a dual-path card of this variant needs {expected} encoder entries "
                f"({'one per branch; V3-V5 list both encoders' if expected > 1 else 'exactly 1 for V1/V2'}), "
                f"got {len(entries)}."
            )
    return errors


def _ablation_errors(ablation: Any) -> list[str]:
    if ablation is None:
        return []
    if not isinstance(ablation, dict):
        return ["ablation must be a mapping or null."]
    errors: list[str] = []
    if not _non_empty_str(ablation.get("run_id")):
        errors.append("ablation.run_id must be a non-empty string.")
    hypotheses = ablation.get("hypotheses")
    if not isinstance(hypotheses, list):
        errors.append("ablation.hypotheses must be a list.")
    else:
        for i, hypothesis in enumerate(hypotheses):
            if not (
                isinstance(hypothesis, dict) and _non_empty_str(hypothesis.get("id")) and _non_empty_str(hypothesis.get("wording"))
            ):
                errors.append(f"ablation.hypotheses[{i}] needs a non-empty id and wording.")
    return errors


def _experimental_errors(card: Mapping[str, Any], contract: CheckpointContract | None) -> list[str]:
    """The D2-option-(a) rules of an experimental card: the single allow-listed override, no held-out block."""
    errors: list[str] = []
    overrides = card.get("inference_overrides")
    if not isinstance(overrides, dict):
        errors.append("an experimental card requires an inference_overrides mapping.")
    elif (
        set(overrides) != {EXPERIMENTAL_OVERRIDE_PATH}
        or overrides.get(EXPERIMENTAL_OVERRIDE_PATH) != EXPERIMENTAL_OVERRIDE_VALUE
    ):
        errors.append(
            "an experimental card allows only the single inference override "
            f"{EXPERIMENTAL_OVERRIDE_PATH}: {EXPERIMENTAL_OVERRIDE_VALUE}."
        )
    mixer = contract.model_config.get("mixer") if contract is not None and isinstance(
        contract.model_config, dict
    ) else None
    if contract is not None and mixer != EXPERIMENTAL_OVERRIDE_MIXER:
        errors.append(
            f"an experimental card's inference override is only for a {EXPERIMENTAL_OVERRIDE_MIXER} mixer."
        )
    held = _mapping(card.get("held_out_test"))
    count = held.get("test_access_count")
    if not (held.get("status") == HELD_OUT_NOT_EVALUATED_STATUS and _is_count(count) and count == 0):
        errors.append("an experimental card requires held_out_test.status 'not_yet_evaluated' with test_access_count 0.")
    return errors


def _deployment_errors(
    card: Mapping[str, Any],
    deployment: Any,
    deployed_variant: str | None,
    contract: CheckpointContract | None = None,
) -> list[str]:
    if deployment is None:
        return []
    if not isinstance(deployment, dict):
        return ["deployment must be a mapping or null."]
    errors: list[str] = []
    status, variant_id = deployment.get("status"), deployment.get("variant_id")
    if status not in _DEPLOYMENT_STATUSES:
        errors.append(f"deployment.status must be one of {list(_DEPLOYMENT_STATUSES)}.")
    if status == DEPLOYMENT_EXPERIMENTAL:
        # M1 has no V-variant: variant_id is optional (but still validated when present) and
        # selected_by never applies; the override and held-out rules carry the registration.
        if variant_id is not None:
            if not _is_variant(variant_id):
                errors.append("deployment.variant_id must match ^V[0-9]+$.")
            elif _mapping(card.get("model")).get("variant") is not None and _mapping(card.get("model")).get(
                "variant"
            ) != variant_id:
                errors.append("deployment.variant_id does not equal model.variant.")
        if "selected_by" in deployment:
            errors.append("deployment.selected_by is only for a deployed model.")
        errors.extend(_experimental_errors(card, contract))
    elif status == DEPLOYMENT_DEPLOYED and _is_fixed_split(card):
        if variant_id != FIXED_SPLIT_VARIANT:
            errors.append(f"deployment.variant_id must be {FIXED_SPLIT_VARIANT!r} for a fixed-split model.")
        if deployed_variant is not None:
            errors.append("a fixed-split model is not the protocol's deployed_variant.")
    else:
        if not _is_variant(variant_id):
            errors.append("deployment.variant_id must match ^V[0-9]+$.")
        else:
            card_variant = _mapping(card.get("model")).get("variant")
            if card_variant is not None and card_variant != variant_id:
                errors.append("deployment.variant_id does not equal model.variant.")
    sha = deployment.get("eval_protocol_sha256")
    if not (isinstance(sha, str) and _SHA256_HEX.fullmatch(sha)):
        errors.append("deployment.eval_protocol_sha256 must be a 64-character lower-case hex digest.")
    if status == DEPLOYMENT_DEPLOYED and not _is_fixed_split(card):
        if deployment.get("selected_by") != DEPLOYED_SELECTED_BY:
            errors.append(f"deployment.selected_by must be {DEPLOYED_SELECTED_BY!r} for a deployed model.")
        if deployed_variant is not None and variant_id != deployed_variant:
            errors.append("deployment.variant_id does not equal the protocol's deployed_variant.")
    elif status == DEPLOYMENT_ABLATION_MEMBER:
        if "selected_by" in deployment:
            errors.append("deployment.selected_by is only for a deployed model.")
        if not _non_empty_str(_mapping(card.get("ablation")).get("run_id")):
            errors.append("an ablation_member card requires ablation.run_id.")
    return errors


def _v11_errors(
    card: Mapping[str, Any], contract: CheckpointContract | None, deployed_variant: str | None
) -> list[str]:
    """The ``model-card/1.1`` rules of D-37: licences, encoder count, ablation, deployment and fusion."""
    errors = _v11_encoder_errors(card, contract)
    errors.extend(_ablation_errors(card.get("ablation")))
    errors.extend(_deployment_errors(card, card.get("deployment"), deployed_variant, contract))
    if contract is not None and _mapping(card.get("model")).get("fusion") != _contract_fusion(contract):
        errors.append("model.fusion does not equal the checkpoint's fusion.")
    return errors


def _recorded_run_levels(card: Mapping[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
    """``(levels, errors)`` of ``provenance.run_honesty_levels``; ``levels`` is ``None`` when the card records none."""
    raw = _mapping(card.get("provenance")).get("run_honesty_levels")
    if raw is None:
        return None, []
    if not isinstance(raw, dict) or set(raw) != {"cv", "refit"} or not all(
        value is None or value in _VALID_HONESTY for value in raw.values()
    ):
        return None, [f"provenance.run_honesty_levels must map cv and refit to one of {list(_VALID_HONESTY)} or null."]
    return raw, []


def _is_fixed_split(card: Mapping[str, Any]) -> bool:
    return _mapping(card.get("deployment")).get("selected_by") == DEPLOYED_SELECTED_BY_FIXED_SPLIT


def _fixed_split_errors(card: Mapping[str, Any], contract: CheckpointContract | None) -> list[str]:
    """What replaces the refit rules for a fixed-split model: the recorded split training and its evaluated test part."""
    errors: list[str] = []
    split = _mapping(_mapping(card.get("protocol")).get("fixed_split"))
    if not split:
        errors.append("protocol.fixed_split is required for a fixed-split card.")
    if contract is not None and _mapping(_mapping(contract.training).get("fixed_split")) != split:
        errors.append("protocol.fixed_split does not equal the checkpoint's training.fixed_split.")
    held = _mapping(card.get("held_out_test"))
    if card.get("schema") != MODEL_CARD_SCHEMA_1_2 or held.get("status") != HELD_OUT_EVALUATED_STATUS:
        errors.append(f"a fixed-split card must be a {MODEL_CARD_SCHEMA_1_2} card with an evaluated held_out_test block.")
    return errors


def _trained_requirements(card: Mapping[str, Any], contract: CheckpointContract | None) -> list[str]:
    errors: list[str] = []
    if not _mapping(card.get("cv_estimate")):
        errors.append("cv_estimate is required for a trained card.")
    calibration = _mapping(card.get("calibration"))
    if not calibration:
        errors.append("calibration is required for a trained card.")
    elif calibration.get("at_bound") is not False:
        errors.append("calibration.at_bound must be false: a temperature at its fitting bound is never shipped.")
    fixed_split = _is_fixed_split(card)
    if fixed_split:
        errors.extend(_fixed_split_errors(card, contract))
    elif not _mapping(_mapping(card.get("protocol")).get("refit")):
        errors.append("protocol.refit is required for a trained card (a fold checkpoint has no refit).")
    scope = _mapping(_mapping(card.get("task")).get("scope_statement"))
    if scope.get("en") != SCOPE_STATEMENT_EN:
        errors.append("task.scope_statement.en must be the fixed scope statement.")
    if contract is not None:
        if not fixed_split and (
            not isinstance(contract.training, dict) or not _mapping(contract.training.get("refit"))
        ):
            errors.append("the checkpoint contract has no training.refit block (fold checkpoint).")
        if not isinstance(contract.calibration, dict):
            errors.append("the checkpoint contract has no calibration block.")
    return errors


def _held_out_errors(held_out: Any, card: Mapping[str, Any] | None = None) -> list[str]:
    """The ``held_out_test`` rules. The D-33 evaluated-block rules apply to ``model-card/1.2`` cards (``card``).

    A 1.0 or 1.1 card that says ``evaluated`` keeps the Phase 7 rule (``test_access_count >= 1``); only a 1.2 card is
    written by :func:`apply_held_out_results`, which is where a real block comes from.
    """
    if not isinstance(held_out, dict):
        return ["held_out_test must be a mapping."]
    status, count = held_out.get("status"), held_out.get("test_access_count")
    errors: list[str] = []
    if status not in _VALID_HELD_OUT:
        errors.append(f"held_out_test.status must be one of {list(_VALID_HELD_OUT)}.")
    if not (isinstance(count, int) and not isinstance(count, bool) and count >= 0):
        errors.append("held_out_test.test_access_count must be an integer >= 0.")
    elif status == HELD_OUT_EVALUATED_STATUS and count < 1:
        errors.append("held_out_test.status 'evaluated' requires test_access_count >= 1.")
    elif status == HELD_OUT_NOT_EVALUATED_STATUS and count != 0:
        errors.append("held_out_test.status 'not_yet_evaluated' requires test_access_count == 0.")
    if status == HELD_OUT_NOT_EVALUATED_STATUS and held_out.get("text") != HELD_OUT_NOT_EVALUATED:
        errors.append(f"held_out_test.text must be {HELD_OUT_NOT_EVALUATED!r} while not evaluated.")
    if status == HELD_OUT_EVALUATED_STATUS:
        if _is_count(count) and count > 1 and any(_ONCE_PHRASE.search(text) for text in _block_strings(held_out)):
            errors.append("held_out_test must not say 'evaluated once' when test_access_count > 1.")
        if isinstance(card, Mapping) and card.get("schema") == MODEL_CARD_SCHEMA_1_2:
            errors.extend(_evaluated_block_errors(held_out, card))
    return errors


def _block_strings(node: Any) -> list[str]:
    """Every string value in a nested block (keys excluded)."""
    if isinstance(node, str):
        return [node]
    if isinstance(node, Mapping):
        return [text for value in node.values() for text in _block_strings(value)]
    if isinstance(node, (list, tuple)):
        return [text for value in node for text in _block_strings(value)]
    return []


def _is_finite_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _metric_errors(node: Any, path: str) -> list[str]:
    """``ci95`` rule for every metric entry (a mapping with a ``value``) under ``held_out_test.metrics``.

    An entry whose value is ``None`` (a metric the test set cannot support) needs no interval; it says why in ``reason``.
    """
    if not isinstance(node, Mapping):
        return []
    if "value" in node:
        value, ci95 = node.get("value"), node.get("ci95")
        errors: list[str] = []
        if value is None:
            return errors
        if not _is_finite_number(value):
            errors.append(f"{path}.value must be a finite number or null.")
        if not (isinstance(ci95, (list, tuple)) and len(ci95) == 2 and all(_is_finite_number(x) for x in ci95)):
            errors.append(f"{path}.ci95 must be a list of two numbers for a metric that has a value.")
        return errors
    return [error for key, child in node.items() for error in _metric_errors(child, f"{path}.{key}")]


def _evaluated_block_errors(held_out: Mapping[str, Any], card: Mapping[str, Any]) -> list[str]:
    """The D-33 rules of an evaluated block: label, patients, run id, weights binding, intervals, 12-hex prefixes."""
    errors: list[str] = []
    label = held_out.get("label")
    if not (isinstance(label, str) and label.startswith(wording.HELD_OUT_LABEL_PREFIX)):
        errors.append(f"held_out_test.label must start with {wording.HELD_OUT_LABEL_PREFIX!r}.")
    n_patients = held_out.get("n_patients")
    if not (_is_count(n_patients) and n_patients >= 1):
        errors.append("held_out_test.n_patients must be an integer >= 1.")
    run_id = held_out.get("test_run_id")
    if not (isinstance(run_id, str) and HELD_OUT_RUN_ID_PATTERN.fullmatch(run_id)):
        errors.append("held_out_test.test_run_id must match YYYYMMDD-HHMM_heldout_<8 hex>.")
    model = _mapping(card.get("model"))
    card_prefix = model.get("weights_sha256_prefix")
    if card_prefix is None and isinstance(model.get("weights_sha256"), str):
        card_prefix = model["weights_sha256"][:12]
    member_prefix = held_out.get("member_weights_sha256_prefix")
    if not (isinstance(member_prefix, str) and member_prefix == card_prefix):
        errors.append("held_out_test.member_weights_sha256_prefix must equal the card's model.weights_sha256_prefix.")
    for field in _HELD_OUT_PREFIX_FIELDS:
        value = held_out.get(field)
        if value is not None and not (isinstance(value, str) and _SHA256_PREFIX_HEX.fullmatch(value)):
            errors.append(f"held_out_test.{field} must be a 12-character lower-case hex prefix.")
    metrics = held_out.get("metrics")
    if metrics is not None and not isinstance(metrics, Mapping):
        errors.append("held_out_test.metrics must be a mapping.")
    errors.extend(_metric_errors(metrics, "held_out_test.metrics"))
    errors.extend(_attention_block_errors(held_out))
    return errors


_ATTENTION_LEAVES = ("randomisation_median_rho", "attention_uv_median_rho", "deletion_d_q10", "fold_stability_median_rho")
_ATTENTION_LEVEL_KEYS = ("randomisation_stage", "randomisation_level", "attention_uv_median_rho", "attention_uv_level")


def _attention_block_errors(held_out: Mapping[str, Any]) -> list[str]:
    """The ``held_out_test.attention_checks`` rules of a 1.2 evaluated block (16-30, D-23, D-33).

    A mapping needs a ``{value, ci95, reason}`` leaf with a two-number ``ci95`` for every present rho or deletion value
    and a non-empty ``caveat``. The four additive keys (``randomisation_stage``, ``randomisation_level``,
    ``attention_uv_median_rho``, ``attention_uv_level``) come all or none, and the level, stage and second level must be
    the pre-registered ones. The 16-02 shape (no additive keys) stays valid. Without checks the block says why in
    ``attention_checks_reason``.
    """
    path = "held_out_test.attention_checks"
    attention = held_out.get("attention_checks")
    if attention is None:
        reason = held_out.get("attention_checks_reason")
        if not (isinstance(reason, str) and reason.strip()):
            return ["held_out_test.attention_checks_reason must be a non-empty string when attention_checks is null."]
        return []
    if not isinstance(attention, Mapping):
        return [f"{path} must be a mapping or null."]
    errors: list[str] = []
    for key in _ATTENTION_LEAVES:
        if key not in attention:
            continue
        leaf = attention[key]
        if not isinstance(leaf, Mapping) or "value" not in leaf:
            errors.append(f"{path}.{key} must be a mapping with a value.")
            continue
        errors.extend(_metric_errors(leaf, f"{path}.{key}"))
    caveat = attention.get("caveat")
    if not (isinstance(caveat, str) and caveat.strip()):
        errors.append(f"{path}.caveat must be a non-empty string.")
    present = [key for key in _ATTENTION_LEVEL_KEYS if key in attention]
    if present and len(present) != len(_ATTENTION_LEVEL_KEYS):
        missing = [key for key in _ATTENTION_LEVEL_KEYS if key not in attention]
        errors.append(f"{path} carries only some of the randomisation level keys; missing {missing}.")
    elif present:
        level, stage = attention["randomisation_level"], attention["randomisation_stage"]
        if level != HELD_OUT_RANDOMISATION_FLAG_LEVEL:
            errors.append(f"{path}.randomisation_level must be {HELD_OUT_RANDOMISATION_FLAG_LEVEL!r}.")
        if stage != HELD_OUT_RANDOMISATION_LEVELS[HELD_OUT_RANDOMISATION_FLAG_LEVEL]:
            errors.append(
                f"{path}.randomisation_stage must be {HELD_OUT_RANDOMISATION_LEVELS[HELD_OUT_RANDOMISATION_FLAG_LEVEL]!r}."
            )
        if attention["attention_uv_level"] != "attention_head":
            errors.append(f"{path}.attention_uv_level must be 'attention_head'.")
    return errors


# --------------------------------------------------------------------------- 1.2: apply the evaluated block (D-33)
def _held_out_honesty_note(note: Any) -> str:
    """``honesty_note`` with its "not yet evaluated" clause replaced by :data:`HELD_OUT_HONESTY_CLAUSE` (idempotent)."""
    text = note if isinstance(note, str) else ""
    if HELD_OUT_HONESTY_CLAUSE in text:
        return text
    if _HONESTY_NOT_EVALUATED_CLAUSE in text:
        return text.replace(_HONESTY_NOT_EVALUATED_CLAUSE, HELD_OUT_HONESTY_CLAUSE)
    return f"{text}; {HELD_OUT_HONESTY_CLAUSE}" if text else HELD_OUT_HONESTY_CLAUSE


def apply_held_out_results(card: Mapping[str, Any], block: Mapping[str, Any]) -> dict[str, Any]:
    """A new ``model-card/1.2`` card whose top-level ``held_out_test`` is ``block`` (D-33; ``card`` is not modified).

    ``card`` may be 1.0, 1.1 or already 1.2 (applying the same block twice changes nothing more). The block lives at
    the top-level key ``held_out_test`` (RESEARCH C1), not at ``metrics.held_out_test``, and keeps ``status``, ``text``
    and ``test_access_count`` for the existing consumers. The ``honesty_note`` drops "held-out test not yet evaluated"
    for :data:`HELD_OUT_HONESTY_CLAUSE`, and :data:`HELD_OUT_LIMITATION` is appended once. This never calls
    :func:`build_model_card` and does not validate: the caller runs :func:`validate_model_card` (or
    :func:`load_model_card` on a temp copy) before writing the card.
    """
    updated = copy.deepcopy(dict(card))
    updated["schema"] = MODEL_CARD_SCHEMA_1_2
    updated["held_out_test"] = copy.deepcopy(dict(block))
    updated["honesty_note"] = _held_out_honesty_note(updated.get("honesty_note"))
    limitations = updated.get("limitations")
    limitations = list(limitations) if isinstance(limitations, list) else []
    if HELD_OUT_LIMITATION not in limitations:
        limitations.append(HELD_OUT_LIMITATION)
    updated["limitations"] = limitations
    return updated


# --------------------------------------------------------------------------- note helpers (07-REVIEW WR-04)
def card_refit_note(card: Mapping[str, Any]) -> str | None:
    """The limitation sentence that qualifies a fixed-epoch refit (starts with ``REFIT_LIMITATION_PREFIX``), or ``None``."""
    limitations = card.get("limitations") if isinstance(card, Mapping) else None
    if not isinstance(limitations, list):
        return None
    return next((item for item in limitations if isinstance(item, str) and item.startswith(REFIT_LIMITATION_PREFIX)), None)


def card_calibration_note(card: Mapping[str, Any]) -> str | None:
    """``calibration.qualification`` of a validated card, or ``None`` (a synthetic card has no calibration)."""
    calibration = card.get("calibration") if isinstance(card, Mapping) else None
    qualification = _mapping(calibration).get("qualification")
    return qualification if isinstance(qualification, str) and qualification else None


# --------------------------------------------------------------------------- loading
def load_model_card(model_dir: Path) -> dict[str, Any] | None:
    """The card of the checkpoint in ``model_dir``, or ``None`` (never raises, never imports torch).

    ``None`` when the card is missing, unreadable, invalid, or its ``weights_sha256`` differs from
    ``checkpoint.json``'s, so a stale card is never shown (R-29). Unknown keys are ignored.
    """
    directory = Path(model_dir)
    try:
        card = json.loads((directory / MODEL_CARD_FILE).read_text(encoding="utf-8"))
        checkpoint = json.loads((directory / CHECKPOINT_JSON).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(card, dict) or not isinstance(checkpoint, dict):
        return None
    try:
        contract = read_contract(directory)
    except CheckpointError:
        return None
    if checkpoint.get("weights_sha256") != _mapping(card.get("model")).get("weights_sha256"):
        return None
    if validate_model_card(card, contract=contract):
        return None
    return card
