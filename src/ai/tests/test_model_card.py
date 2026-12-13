"""Model card ``model-card/1.0``, ``/1.1`` and ``/1.2``: build, validate, load (D-30, D-37, R-29; Phase 16 D-33).

Only synthetic contracts and synthetic dataset summaries are used.
"""

from __future__ import annotations

import copy
import dataclasses
import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest
from test_abmil_and_checkpoint import make_contract, make_dual_contract

from wsi_ai.datasets import tcga_nsclc
from wsi_ai.evaluation import wording
from wsi_ai.features.encoder_specs import ENCODER_SPECS
from wsi_ai.models import model_card as model_card_module
from wsi_ai.models.abmil import ABMILConfig
from wsi_ai.models.checkpoint import (
    PROVENANCE_TRAINED,
    CheckpointContract,
    save_checkpoint,
)
from wsi_ai.models.dual_path import DualPathABMIL, DualPathABMILConfig
from wsi_ai.models.model_card import (
    DEPLOYED_SELECTED_BY,
    HELD_OUT_NOT_EVALUATED,
    HELD_OUT_RUN_ID_PATTERN,
    LICENSE_NOTICE_NC,
    LIMITATIONS,
    MODEL_CARD_SCHEMA,
    MODEL_CARD_SCHEMA_1_1,
    MODEL_CARD_SCHEMA_1_2,
    SCOPE_STATEMENT_EN,
    URL_FIELDS,
    apply_held_out_results,
    build_model_card,
    build_synthetic_card,
    calibration_qualification,
    load_model_card,
    validate_model_card,
)
from wsi_ai.privacy import scan_public_payload
from wsi_ai.tasks.task_config import TaskConfig

WEIGHTS_SHA = "a" * 64
CONTRACT_SHA = "b" * 64
RESNET = {
    "encoder_id": "resnet50_trunc_imagenet",
    "encoder_version": "1.0.0",
    "encoder_weights_sha256": "c" * 64,
    "preprocessing_fingerprint": "527fffca099d25b1",
}
CV = {
    "cv_run_id": "20260901T000000Z_cv-v0_abcd1234",
    "cv_split_sha256": "d" * 64,
    "test_set_sha256": "e" * 64,
    "eval_protocol_sha256": "f" * 64,
    "grouping": "site",
    "n_folds": 5,
    "n_repeats": 3,
    "label": "model-selection estimate",
    "summary": {"roc_auc": {"mean": 0.9, "sd": 0.02, "ci95": [0.88, 0.92], "ci_method": "t"}},
    "lr_selection": {"pilot_run_id": "20260820T000000Z_pilot-g_01234567", "learning_rate": 0.0003},
}
REFIT = {"train_n": 800, "inner_val_n": 100, "best_epoch": 17, "stopped_early": True, "seed": 7}
CALIBRATION = {
    "method": "temperature",
    "temperature": 1.3,
    "fitted_on": "pooled_oof_logits",
    "n_predictions": 4500,
    "repeats": 3,
    "log_t_bounds": [-3.0, 3.0],
    "source_run_id": CV["cv_run_id"],
    "after_crossfit": {"brier": 0.1, "ece_em5": 0.03, "nll": 0.3},
    "note": "Fitted on pooled out-of-fold logits.",
}
CV_SUMMARY = {
    "label": "model-selection estimate",
    "n_patients": 900,
    "n_slides": 1000,
    "metrics": {"roc_auc": {"mean": 0.9, "sd": 0.02, "ci95": [0.88, 0.92], "ci_method": "t", "n": 15}},
    "pooled_oof": {"roc_auc": 0.89},
}
TEMPERATURE = {
    "temperature": 1.3,
    "log_t": 0.262,
    "n_predictions": 4500,
    "fitted_on": "pooled_oof_logits",
    "repeats": 3,
    "bounds": [-3.0, 3.0],
    "at_bound": False,
    "per_repeat_t": [1.25, 1.3, 1.35],
    "before": {"brier": 0.12, "ece_em5": 0.06, "ece_ew10": 0.07, "nll": 0.4},
    "after_crossfit": {
        "brier": 0.1, "ece_em5": 0.03, "ece_ew10": 0.04, "nll": 0.3, "n_fits": 45, "n_fits_at_bound": 0,
    },
    "after_insample": {"brier": 0.1, "ece_em5": 0.02, "ece_ew10": 0.03, "nll": 0.29},
    "transfer_note": "T is fitted on cross-validation logits and applied to the refit model.",
}
BIAS = {"site_probe": {"auc": 0.7}, "scanner_probe": {"auc": 0.6}, "confounder_baselines": {}, "flags": []}
CV_MANIFEST = {
    "run_id": CV["cv_run_id"], "git": {"commit": "1234567", "dirty": False}, "test_access_count": 0,
    "honesty_level": "TRAINED-ON-REAL",
}
REFIT_MANIFEST = {
    "run_id": "20260905T000000Z_refit-v0_89abcdef",
    "git": {"commit": "1234567", "dirty": False},
    "software": {"python": "3.12.0", "torch": "2.5.0"},
    "config": {"path": "experiments/configs/refit.yaml", "sha256": "9" * 64},
    "variant": "V0",
    "test_access_count": 0,
    "honesty_level": "TRAINED-ON-REAL",
}


def trained_task() -> TaskConfig:
    return TaskConfig.from_dict(
        {
            "task_id": tcga_nsclc.TASK_ID,
            "task_name": "NSCLC histological subtype: LUAD vs LUSC",
            "label_mapping": {"LUAD": 0, "LUSC": 1},
            "label_source": "GDC cases metadata (Data Release 0.0)",
            "dataset": {
                "name": "tcga_nsclc_luad_lusc_v1",
                "source": "NCI Genomic Data Commons",
                "gdc_data_release": "0.0",
                "dbgap_accession": "phs000000",
                "counts": {
                    "patients": 900,
                    "slides": 1000,
                    "per_class": {"LUAD": 450, "LUSC": 450},
                    "institutions": {"selected": 40, "test": 8, "dev": 32},
                },
                "cohort_id": "cohort_" + "0" * 16,
                "label_csv_sha256": "a" * 64,
                "selection_manifest_sha256": "b" * 64,
                "selection_config_fingerprint": "c" * 16,
                "synthetic": True,
                "selection_manifest": "../../data/raw/x.csv",
            },
            "class_display_names": tcga_nsclc.CLASS_DISPLAY_NAMES,
        }
    )


def trained_contract(**overrides) -> CheckpointContract:
    base = dict(
        model_id="tcga_nsclc_v0_abmil_resnet50trunc_v1",
        model_version="1.0.0",
        model_config=ABMILConfig(in_dim=32, num_classes=2, hidden_dim=16, attention_dim=8, dropout=0.25).to_dict(),
        task={
            "task_id": tcga_nsclc.TASK_ID,
            "task_name": "NSCLC histological subtype: LUAD vs LUSC",
            "label_mapping": {"LUAD": 0, "LUSC": 1},
            "num_classes": 2,
            "prediction_unit": "slide",
        },
        encoder=dict(RESNET),
        training={"cv": copy.deepcopy(CV), "refit": dict(REFIT)},
        calibration=copy.deepcopy(CALIBRATION),
        weights_sha256=WEIGHTS_SHA,
        provenance=PROVENANCE_TRAINED,
    )
    base.update(overrides)
    contract = make_contract(**base)
    assert contract.validate() == []
    return contract


def synthetic_contract() -> CheckpointContract:
    contract = make_contract()
    contract.weights_sha256 = WEIGHTS_SHA
    assert contract.validate() == []
    return contract


def build_trained(**overrides) -> tuple[CheckpointContract, dict]:
    contract = trained_contract()
    kwargs = dict(
        cv_summary=CV_SUMMARY,
        calibration=TEMPERATURE,
        bias=BIAS,
        cv_manifest=CV_MANIFEST,
        refit_manifest=REFIT_MANIFEST,
        task=trained_task(),
        contract_sha256=CONTRACT_SHA,
    )
    kwargs.update(overrides)
    return contract, build_model_card(contract, **kwargs)


def write_model_dir(directory: Path, contract: CheckpointContract, card: object | None) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "checkpoint.json").write_text(json.dumps(contract.to_dict()))
    if card is not None:
        (directory / "model_card.json").write_text(json.dumps(card))
    return directory


# --------------------------------------------------------------------------- build
def test_trained_card_has_d30_blocks():
    contract, card = build_trained()
    assert card["schema"] == MODEL_CARD_SCHEMA == "model-card/1.0"
    assert validate_model_card(card, contract=contract) == []
    model = card["model"]
    assert model["weights_sha256"] == WEIGHTS_SHA and model["weights_sha256_prefix"] == WEIGHTS_SHA[:12]
    assert model["contract_sha256"] == CONTRACT_SHA and model["variant"] == "V0"
    assert card["encoders"][0]["note"] == "ImageNet-pretrained, not a pathology foundation model"
    assert card["task"]["scope_statement"] == {"en": SCOPE_STATEMENT_EN, "vi": None}
    assert card["task"]["vi_status"] == "UNVERIFIED"
    assert card["training_data"]["n_patients"] == {"LUAD": 450, "LUSC": 450}
    assert card["training_data"]["n_institutions"] == 40
    assert card["cv_estimate"] == {
        "metric": "roc_auc", "mean": 0.9, "sd": 0.02, "ci95": [0.88, 0.92], "ci_method": "t", "J": 15,
        "label": "model-selection estimate",
    }
    assert card["calibration"]["before"] == TEMPERATURE["before"]
    assert "Brier score" in card["calibration"]["note"]
    assert card["confidence_bands"] is None and card["shortcut_review"] is None
    assert card["honesty_level"] == "TRAINED-ON-REAL"
    assert card["honesty_note"] == "CV model-selection estimate; held-out test not yet evaluated"
    assert card["limitations"] == list(LIMITATIONS) and len(LIMITATIONS) == 9
    assert card["provenance"]["refit_run_id"] == REFIT_MANIFEST["run_id"]
    assert card["provenance"]["task_config_sha256"] == "9" * 64
    json.dumps(card)


def test_shortcut_note_is_recorded():
    _, card = build_trained(shortcut_note="Site probe flagged; reviewed by the team.")
    assert card["shortcut_review"] == {"triggered": True, "note": "Site probe flagged; reviewed by the team."}


def test_trained_card_requires_cv_calibration_refit():
    contract, card = build_trained()
    for path, needle in (
        (("cv_estimate",), "cv_estimate"),
        (("calibration",), "calibration"),
        (("protocol", "refit"), "protocol.refit"),
    ):
        broken = copy.deepcopy(card)
        node = broken
        for key in path[:-1]:
            node = node[key]
        node[path[-1]] = None
        errors = validate_model_card(broken, contract=contract)
        assert any(needle in e and "required" in e for e in errors), (path, errors)

    fold = trained_contract(
        training={"cv": {**CV, "fold": 0}},
        calibration=None,
    )
    assert fold.validate() == []
    with pytest.raises(ValueError, match="fold checkpoint"):
        build_model_card(
            fold, cv_summary=CV_SUMMARY, calibration=TEMPERATURE, bias=BIAS, cv_manifest=CV_MANIFEST,
            refit_manifest=REFIT_MANIFEST, task=trained_task(), contract_sha256=CONTRACT_SHA,
        )
    assert validate_model_card(card, contract=fold)  # a card never validates against a fold contract


def test_held_out_text_when_no_access():
    _, card = build_trained()
    assert card["held_out_test"] == {
        "status": "not_yet_evaluated",
        "text": HELD_OUT_NOT_EVALUATED,
        "test_access_count": 0,
    }
    assert HELD_OUT_NOT_EVALUATED == "Held-out test: not yet evaluated"


def test_evaluated_status_requires_access():
    contract, card = build_trained()
    card["held_out_test"] = {"status": "evaluated", "text": "evaluated", "test_access_count": 0}
    assert any("test_access_count >= 1" in e for e in validate_model_card(card, contract=contract))
    card["held_out_test"]["test_access_count"] = 1
    assert validate_model_card(card, contract=contract) == []


def test_not_yet_evaluated_requires_zero_access_count(tmp_path):
    contract, card = build_trained()
    card["held_out_test"]["test_access_count"] = 1
    assert any("test_access_count == 0" in e for e in validate_model_card(card, contract=contract))
    assert load_model_card(write_model_dir(tmp_path / "touched", contract, card)) is None
    assert load_model_card(write_model_dir(tmp_path / "clean", contract, build_trained()[1])) is not None


@pytest.mark.parametrize(
    "manifest_patch",
    [{"test_access_count": 1}, {"test_lock": {"access_count_after": 1}}, {"test_access_count": None}],
)
@pytest.mark.parametrize("which", ["cv_manifest", "refit_manifest"])
def test_build_refuses_manifests_with_test_access(which, manifest_patch):
    base = copy.deepcopy(CV_MANIFEST if which == "cv_manifest" else REFIT_MANIFEST)
    base.update(manifest_patch)
    with pytest.raises(ValueError, match="held-out test|test_access_count"):
        build_trained(**{which: base})
    clean = {**copy.deepcopy(REFIT_MANIFEST), "test_lock": {"access_count_after": 0}}
    _, card = build_trained(refit_manifest=clean)
    assert card["held_out_test"]["test_access_count"] == 0


def test_card_carries_temperature_flags():
    _, card = build_trained()  # the contract calibration has no flags: fall back to temperature.json
    assert card["calibration"]["at_bound"] is False
    assert card["calibration"]["n_fits_at_bound"] == 0
    assert card["calibration"]["per_repeat_t"] == TEMPERATURE["per_repeat_t"]
    own = {**copy.deepcopy(CALIBRATION), "at_bound": False, "n_fits_at_bound": 0, "per_repeat_t": [1.3, 1.3, 1.3]}
    contract = trained_contract(calibration=own)
    card = build_model_card(
        contract, cv_summary=CV_SUMMARY, calibration=TEMPERATURE, bias=BIAS, cv_manifest=CV_MANIFEST,
        refit_manifest=REFIT_MANIFEST, task=trained_task(), contract_sha256=CONTRACT_SHA,
    )
    assert card["calibration"]["per_repeat_t"] == [1.3, 1.3, 1.3]  # the contract wins over temperature.json


def test_card_refuses_at_bound_temperature():
    with pytest.raises(ValueError, match="at_bound"):
        build_trained(calibration={**copy.deepcopy(TEMPERATURE), "at_bound": True})
    at_bound_contract = trained_contract(calibration={**copy.deepcopy(CALIBRATION), "at_bound": True})
    with pytest.raises(ValueError, match="at_bound"):
        build_model_card(
            at_bound_contract, cv_summary=CV_SUMMARY, calibration=TEMPERATURE, bias=BIAS, cv_manifest=CV_MANIFEST,
            refit_manifest=REFIT_MANIFEST, task=trained_task(), contract_sha256=CONTRACT_SHA,
        )
    contract, card = build_trained()
    for bad in (True, None, "false", 0):
        edited = copy.deepcopy(card)
        edited["calibration"]["at_bound"] = bad
        assert any("calibration.at_bound must be false" in e for e in validate_model_card(edited, contract=contract))
    del card["calibration"]["at_bound"]
    assert any("calibration.at_bound must be false" in e for e in validate_model_card(card, contract=contract))
    missing = {**copy.deepcopy(TEMPERATURE)}
    del missing["at_bound"]
    with pytest.raises(ValueError, match="at_bound"):
        build_trained(calibration=missing)


def test_calibration_qualification_is_generated():
    temperature = {
        "before": {"brier": 0.214, "ece_em5": 0.036, "nll": 0.622},
        "after_crossfit": {"brier": 0.218, "ece_em5": 0.042, "nll": 0.631},
    }
    text = calibration_qualification(temperature)
    for needle in ("0.214", "0.218", "0.036", "0.042", "0.622", "0.631", "lower is better", "refit", "5 equal-mass bins"):
        assert needle in text, needle
    assert not any(word in text.lower() for word in ("severity", "diagnos", "detect"))
    assert calibration_qualification(
        {"before": {"brier": 0.1, "ece_em5": 0.2, "nll": 0.3}, "after_crossfit": {"brier": 0.5, "ece_em5": 0.6, "nll": 0.7}}
    ) != text  # nothing is hard-coded
    with pytest.raises(ValueError):
        calibration_qualification({"before": {"brier": 0.1}, "after_crossfit": {}})
    _, card = build_trained(calibration={**copy.deepcopy(TEMPERATURE), **temperature})
    assert card["calibration"]["qualification"] == text


def v0_contract(**overrides) -> CheckpointContract:
    config = ABMILConfig(in_dim=32, num_classes=2, hidden_dim=256, attention_dim=128, dropout=0.35, gated=True)
    return trained_contract(model_config=config.to_dict(), **overrides)


def build_for(contract: CheckpointContract, **overrides) -> dict:
    kwargs = {
        "cv_summary": CV_SUMMARY, "calibration": TEMPERATURE, "bias": BIAS, "cv_manifest": CV_MANIFEST,
        "refit_manifest": REFIT_MANIFEST, "task": trained_task(), "contract_sha256": CONTRACT_SHA,
    }
    kwargs.update(overrides)
    return build_model_card(contract, **kwargs)


def test_architecture_description_comes_from_the_contract():
    assert model_card_module.describe_architecture(v0_contract()) == (
        "resnet50_trunc_imagenet (frozen) → gated ABMIL (256/128, dropout 0.35) → linear head"
    )
    config = ABMILConfig(in_dim=32, num_classes=2, hidden_dim=64, attention_dim=128, dropout=0.35, gated=False)
    assert model_card_module.describe_architecture(trained_contract(model_config=config.to_dict())) == (
        "resnet50_trunc_imagenet (frozen) → ABMIL (64/128, dropout 0.35) → linear head"
    )
    two = v0_contract()
    two.encoders = [{"encoder_id": "enc_a"}, {"encoder_id": "enc_b"}]
    assert model_card_module.describe_architecture(two).startswith("enc_a + enc_b (frozen) → gated ABMIL")
    other = v0_contract()
    other.architecture = "transformer_mil"
    assert model_card_module.describe_architecture(other) == "resnet50_trunc_imagenet (frozen) → transformer_mil"
    card = build_for(v0_contract())
    assert card["model"]["architecture_description"] == model_card_module.describe_architecture(v0_contract())
    assert card["model"]["architecture"] == "abmil"
    # the fixture contract (hidden 16 / attention 8 / dropout 0.25) is described by its own numbers, not V0's
    assert "ABMIL (16/8, dropout 0.25)" in build_trained()[1]["model"]["architecture_description"]


def _without(contract: CheckpointContract, *keys: str) -> CheckpointContract:
    contract.model_config = {k: v for k, v in contract.model_config.items() if k not in keys}
    return contract


def test_architecture_description_omits_values_the_contract_does_not_record():
    # 07-26 regression: a contract without `dropout` crashed with a TypeError; the card must also never claim a default
    described = model_card_module.describe_architecture(_without(v0_contract(), "dropout"))
    assert described == "resnet50_trunc_imagenet (frozen) → gated ABMIL (256/128) → linear head"
    assert "dropout" not in described
    assert "None" not in described
    assert "0.25" not in described

    no_dims = model_card_module.describe_architecture(_without(v0_contract(), "hidden_dim", "attention_dim"))
    assert no_dims == "resnet50_trunc_imagenet (frozen) → gated ABMIL (dropout 0.35) → linear head"

    one_dim = model_card_module.describe_architecture(_without(v0_contract(), "attention_dim"))
    assert one_dim == "resnet50_trunc_imagenet (frozen) → gated ABMIL (hidden 256, dropout 0.35) → linear head"
    other_dim = model_card_module.describe_architecture(_without(v0_contract(), "hidden_dim"))
    assert other_dim == "resnet50_trunc_imagenet (frozen) → gated ABMIL (attention 128, dropout 0.35) → linear head"

    bare = model_card_module.describe_architecture(
        _without(v0_contract(), "hidden_dim", "attention_dim", "dropout", "gated")
    )
    assert bare == "resnet50_trunc_imagenet (frozen) → ABMIL → linear head"

    # the V0 contract keeps the documented constant
    assert model_card_module.describe_architecture(v0_contract()) == model_card_module.ARCHITECTURE_DESCRIPTION


def test_card_for_a_contract_without_dropout_builds_and_validates():
    contract = _without(trained_contract(), "dropout")
    card = build_for(contract)
    assert "dropout" not in card["model"]["architecture_description"]
    assert card["model"]["architecture_description"] == model_card_module.describe_architecture(contract)
    # validate_model_card compares against describe_architecture(contract), so the two stay consistent
    assert validate_model_card(card, contract=contract) == []


def test_variant_comes_from_the_refit_manifest():
    _, card = build_trained(refit_manifest={**copy.deepcopy(REFIT_MANIFEST), "variant": "V3"})
    assert card["model"]["variant"] == "V3"
    for bad in ("v0", "", None, "V", "V1a", " V0", 3):
        with pytest.raises(ValueError, match="variant"):
            build_trained(refit_manifest={**copy.deepcopy(REFIT_MANIFEST), "variant": bad})
    missing = copy.deepcopy(REFIT_MANIFEST)
    del missing["variant"]
    with pytest.raises(ValueError, match="variant"):
        build_trained(refit_manifest=missing)
    contract, card = build_trained()
    card["model"]["variant"] = "v0"
    assert any("model.variant" in e for e in validate_model_card(card, contract=contract))
    card["model"]["variant"] = None
    assert validate_model_card(card, contract=contract) == []


def test_validate_rejects_description_or_architecture_drift():
    contract, card = build_trained()
    assert validate_model_card(card, contract=contract) == []
    edited = copy.deepcopy(card)
    edited["model"]["architecture_description"] = "resnet50_trunc (frozen, ImageNet) → gated ABMIL (256/128, dropout 0.35) → linear head"
    assert any("architecture_description" in e for e in validate_model_card(edited, contract=contract))
    edited = copy.deepcopy(card)
    edited["model"]["architecture"] = "other_mil"
    assert any("model.architecture " in e for e in validate_model_card(edited, contract=contract))
    # a card built for one checkpoint does not validate against a checkpoint with a different configuration
    wider = trained_contract(
        model_config=ABMILConfig(in_dim=32, num_classes=2, hidden_dim=64, attention_dim=8, dropout=0.25).to_dict()
    )
    assert any("architecture_description" in e for e in validate_model_card(card, contract=wider))
    assert validate_model_card(card) == []  # without a contract nothing is compared


def test_refit_rule_limitation(monkeypatch):
    plain = build_trained()[1]["limitations"]
    assert plain == list(LIMITATIONS)
    refit = {**REFIT, "weights": "final_epoch", "epochs": 39}
    contract = trained_contract(training={"cv": copy.deepcopy(CV), "refit": refit})
    limitations = build_for(contract)["limitations"]
    extra = [text for text in limitations if "fixed 39 epochs" in text]
    assert len(extra) == 1 and "final weights" in extra[0] and "early-stopped fold models" in extra[0]
    assert extra[0] == (
        "The registered model was refit for a fixed 39 epochs on the whole development set and keeps its final "
        "weights (protocol v3); the cross-validation estimate comes from early-stopped fold models, so it "
        "describes the training procedure, not this exact model."
    )
    assert [text for text in limitations if text != extra[0]] == list(LIMITATIONS)  # D-30 order is kept
    best = trained_contract(training={"cv": copy.deepcopy(CV), "refit": {**REFIT, "weights": "best_epoch", "epochs": 39}})
    assert not any("fixed 39 epochs" in text for text in build_for(best)["limitations"])

    from wsi_ai.features import encoder_specs

    spec = encoder_specs.ENCODER_SPECS["resnet50_trunc_imagenet"]
    monkeypatch.setitem(
        encoder_specs.ENCODER_SPECS, "resnet50_trunc_imagenet", dataclasses.replace(spec, pretraining_domain="pathology")
    )
    pathology = build_for(trained_contract())
    assert pathology["encoders"][0]["note"] is None
    assert not any("ImageNet" in text for text in pathology["limitations"])
    assert len(pathology["limitations"]) == len(LIMITATIONS) - 1


# --------------------------------------------------------------------------- dual-path card 1.1 (D-37)
CONVNEXT = "convnextv2_tiny_in22k_imagenet"
SWIN = "swin_tiny_in22k_imagenet"
V4_DESCRIPTION = (
    "ConvNeXtV2-T + Swin-T (frozen, ImageNet-22k→1k) → per-patch LN/align 256 + SE channel attention (r=16) → "
    "gated ABMIL (256/128, dropout 0.35) → linear head"
)
#: variant -> (branches as (role, encoder id), fusion): V1/V2 are single-branch, V3-V5 two-branch.
VARIANTS = {
    "V1": ([("cnn", CONVNEXT)], "concat"),
    "V2": ([("transformer", SWIN)], "concat"),
    "V3": ([("cnn", CONVNEXT), ("transformer", SWIN)], "concat"),
    "V4": ([("cnn", CONVNEXT), ("transformer", SWIN)], "concat_channel_attention"),
    "V5": ([("cnn", CONVNEXT), ("transformer", SWIN)], "concat_residual_mlp"),
}
EVAL_PROTOCOL_SHA = "f" * 64
ABLATION = {
    "run_id": "20260920T000000Z_ablation_01234567",
    "estimate_label": "model-selection estimate",
    "hypotheses": [
        {
            "id": hypothesis, "comparison": f"V4 vs {baseline}", "mean_delta": 0.012, "ci95": [-0.04, 0.06],
            "p_holm": 0.41, "conclusion_code": "inconclusive",
            "wording": f"The difference between V4 and {baseline} is within what this sample size cannot resolve.",
        }
        for hypothesis, baseline in (("H1", "V0"), ("H2", "V3"), ("H3", "V5"))
    ],
    "detectable_delta_note": "With 150 slides only large AUROC differences are detectable.",
}
DEPLOYMENT = {
    "status": "deployed", "variant_id": "V4", "selected_by": DEPLOYED_SELECTED_BY,
    "eval_protocol_sha256": EVAL_PROTOCOL_SHA,
}


def real_encoder_entry(role: str, encoder_id: str) -> dict:
    spec = ENCODER_SPECS[encoder_id]
    return {
        "role": role, "encoder_id": encoder_id, "encoder_version": spec.encoder_version,
        "encoder_weights_sha256": "c" * 64, "preprocessing_fingerprint": spec.preprocessing.fingerprint(),
        "embedding_dim": spec.embedding_dim, "license": spec.license,
    }


def dual_config(variant: str) -> DualPathABMILConfig:
    branches, fusion = VARIANTS[variant]
    return DualPathABMILConfig(
        in_dim=768 * len(branches), num_classes=2, branch_roles=tuple(role for role, _ in branches),
        branch_dims=(768,) * len(branches), fusion=fusion,
    )


def dual_trained_contract(variant: str = "V4", **overrides) -> CheckpointContract:
    """A trained-provenance synthetic dual-path contract with the real encoder ids and V-variant dims."""
    branches, _ = VARIANTS[variant]
    config = dual_config(variant)
    base = dict(
        model_id=f"tcga_nsclc_{variant.lower()}_dual_path_v1",
        model_version="1.0.0",
        model_config=config.to_dict(),
        embedding_dim=config.in_dim,
        encoders=[real_encoder_entry(role, encoder_id) for role, encoder_id in branches],
        task={
            "task_id": tcga_nsclc.TASK_ID,
            "task_name": "NSCLC histological subtype: LUAD vs LUSC",
            "label_mapping": {"LUAD": 0, "LUSC": 1},
            "num_classes": 2,
            "prediction_unit": "slide",
        },
        training={
            "cv": copy.deepcopy(CV),
            "refit": {**REFIT, "weights": "final_epoch", "epochs": 39},
            "ablation": {"variant": variant, "run_id": ABLATION["run_id"]},
        },
        calibration=copy.deepcopy(CALIBRATION),
        weights_sha256=WEIGHTS_SHA,
        provenance=PROVENANCE_TRAINED,
    )
    base.update(overrides)
    contract = make_dual_contract(**base)
    assert contract.validate() == [], contract.validate()
    return contract


def build_dual(contract: CheckpointContract, variant: str | None = None, **overrides) -> dict:
    variant = variant or contract.model_id.split("_")[2].upper()
    kwargs = {
        "cv_summary": CV_SUMMARY, "calibration": TEMPERATURE, "bias": BIAS, "cv_manifest": CV_MANIFEST,
        "refit_manifest": {**copy.deepcopy(REFIT_MANIFEST), "variant": variant}, "task": trained_task(),
        "contract_sha256": CONTRACT_SHA,
    }
    kwargs.update(overrides)
    return build_model_card(contract, **kwargs)


def test_v4_card_1_1_builds_validates_and_loads(tmp_path):
    """Tracer (FUS-04): a deployed V4 card with licences, ablation wording and the exact architecture line loads."""
    contract = dual_trained_contract("V4")
    models = tmp_path / "models"
    contract = save_checkpoint(models / contract.model_id, contract, DualPathABMIL(dual_config("V4")))
    checkpoint_bytes = (models / contract.model_id / "checkpoint.json").read_bytes()
    card = build_dual(
        contract, "V4", contract_sha256=hashlib.sha256(checkpoint_bytes).hexdigest(),
        ablation=copy.deepcopy(ABLATION), deployment=copy.deepcopy(DEPLOYMENT),
    )

    assert card["schema"] == MODEL_CARD_SCHEMA_1_1 == "model-card/1.1"
    assert card["model"]["architecture"] == "dual_path_abmil" and card["model"]["fusion"] == "concat_channel_attention"
    assert card["model"]["architecture_description"] == V4_DESCRIPTION
    assert card["model"]["weights_sha256"] == contract.weights_sha256
    assert card["model"]["weights_sha256_prefix"] == contract.weights_sha256[:12]
    assert [e["role"] for e in card["encoders"]] == ["cnn", "transformer"]
    assert [e["encoder_id"] for e in card["encoders"]] == [CONVNEXT, SWIN]
    assert [e["license_requires_acceptance"] for e in card["encoders"]] == [True, False]
    assert [e["license_id"] for e in card["encoders"]] == ["cc-by-nc-4.0", "mit"]
    assert all(e["note"] == "ImageNet-pretrained, not a pathology foundation model" for e in card["encoders"])
    assert card["license_notice"] == LICENSE_NOTICE_NC == "Non-commercial use only (ConvNeXtV2 weights CC-BY-NC-4.0)"
    assert card["ablation"] == ABLATION and card["deployment"] == DEPLOYMENT
    assert card["held_out_test"] == {
        "status": "not_yet_evaluated", "text": HELD_OUT_NOT_EVALUATED, "test_access_count": 0,
    }
    assert card["honesty_level"] == "TRAINED-ON-REAL"
    assert validate_model_card(card, contract=contract) == []

    # Pitfall 12: the card is written next to the checkpoint and the safe loader accepts it
    directory = models / contract.model_id
    (directory / "model_card.json").write_text(json.dumps(card))
    assert load_model_card(directory) == card


# --------------------------------------------------------------------------- CR-01: honesty follows the runs
SYNTHETIC_RUN = {"honesty_level": "SYNTHETIC-TESTED"}


def synthetic_run_card(**overrides) -> tuple[CheckpointContract, dict]:
    """A trained-provenance contract whose CV and refit runs were SYNTHETIC-TESTED (a synthetic-cohort registration)."""
    contract = trained_contract()
    kwargs = {
        "cv_summary": CV_SUMMARY, "calibration": TEMPERATURE, "bias": BIAS, "task": trained_task(),
        "cv_manifest": {**copy.deepcopy(CV_MANIFEST), **SYNTHETIC_RUN},
        "refit_manifest": {**copy.deepcopy(REFIT_MANIFEST), **SYNTHETIC_RUN}, "contract_sha256": CONTRACT_SHA,
    }
    kwargs.update(overrides)
    return contract, build_model_card(contract, **kwargs)


def test_card_honesty_follows_runs():
    # (07-REVIEW CR-01) synthetic runs can never produce a TRAINED-ON-REAL card
    contract, card = synthetic_run_card()
    assert card["honesty_level"] == "SYNTHETIC-TESTED"
    assert card["honesty_note"] == model_card_module.SYNTHETIC_HONESTY_NOTE
    assert card["provenance"]["run_honesty_levels"] == {"cv": "SYNTHETIC-TESTED", "refit": "SYNTHETIC-TESTED"}
    assert validate_model_card(card, contract=contract) == []

    # one synthetic run is enough to make the card synthetic, in either position
    _, mixed = synthetic_run_card(cv_manifest=copy.deepcopy(CV_MANIFEST))
    assert mixed["honesty_level"] == "SYNTHETIC-TESTED"
    assert mixed["provenance"]["run_honesty_levels"] == {"cv": "TRAINED-ON-REAL", "refit": "SYNTHETIC-TESTED"}
    _, other = synthetic_run_card(refit_manifest={**copy.deepcopy(REFIT_MANIFEST)})
    assert other["honesty_level"] == "SYNTHETIC-TESTED"
    assert other["provenance"]["run_honesty_levels"] == {"cv": "SYNTHETIC-TESTED", "refit": "TRAINED-ON-REAL"}

    # a run manifest that records no level is never read as TRAINED-ON-REAL
    unlabeled = {k: v for k, v in CV_MANIFEST.items() if k != "honesty_level"}
    _, silent = synthetic_run_card(cv_manifest=unlabeled, refit_manifest=copy.deepcopy(REFIT_MANIFEST))
    assert silent["honesty_level"] == "SYNTHETIC-TESTED"
    assert silent["provenance"]["run_honesty_levels"] == {"cv": None, "refit": "TRAINED-ON-REAL"}

    # both runs TRAINED-ON-REAL -> TRAINED-ON-REAL with the CV model-selection note
    _, trained = build_trained()
    assert trained["honesty_level"] == "TRAINED-ON-REAL"
    assert trained["honesty_note"] == "CV model-selection estimate; held-out test not yet evaluated"
    assert trained["provenance"]["run_honesty_levels"] == {"cv": "TRAINED-ON-REAL", "refit": "TRAINED-ON-REAL"}


def test_validate_refuses_trained_card_for_synthetic_runs(tmp_path):
    contract, card = synthetic_run_card()
    forged = copy.deepcopy(card)
    forged["honesty_level"] = "TRAINED-ON-REAL"
    errors = validate_model_card(forged, contract=contract)
    assert any("TRAINED-ON-REAL" in e and "run_honesty_levels" in e for e in errors), errors
    assert load_model_card(write_model_dir(tmp_path / "forged", contract, forged)) is None
    for levels in ({"cv": "TRAINED-ON-REAL", "refit": "SYNTHETIC-TESTED"}, {"cv": None, "refit": "TRAINED-ON-REAL"}):
        partial = copy.deepcopy(forged)
        partial["provenance"]["run_honesty_levels"] = levels
        assert any("run_honesty_levels" in e for e in validate_model_card(partial, contract=contract)), levels
    # editing the recorded levels to look trained does not help once the card is honest about them
    assert validate_model_card(card, contract=contract) == []


def test_trained_contract_synthetic_runs_card_is_valid(tmp_path):
    contract, card = synthetic_run_card()
    assert contract.provenance == PROVENANCE_TRAINED and not contract.is_synthetic
    assert validate_model_card(card, contract=contract) == []
    assert load_model_card(write_model_dir(tmp_path / "synthetic_runs", contract, card)) == card
    # the blanket refusal remains for a card whose recorded runs are trained, or that records no runs (V0 cards)
    _, trained = build_trained()
    claimed = {**copy.deepcopy(trained), "honesty_level": "SYNTHETIC-TESTED"}
    assert any("SYNTHETIC-TESTED" in e for e in validate_model_card(claimed, contract=contract))
    legacy = copy.deepcopy(trained)
    del legacy["provenance"]["run_honesty_levels"]
    assert validate_model_card(legacy, contract=contract) == []  # a Phase 7 V0 card has no recorded run levels
    legacy["honesty_level"] = "SYNTHETIC-TESTED"
    assert any("SYNTHETIC-TESTED" in e for e in validate_model_card(legacy, contract=contract))


# --------------------------------------------------------------------------- 1.1 rules: licences, deployment, counts
def dual_card(variant: str = "V4", **overrides) -> tuple[CheckpointContract, dict]:
    contract = dual_trained_contract(variant)
    return contract, build_dual(contract, variant, **overrides)


def test_dual_path_card_lists_encoders_and_license_notice():
    contract, card = dual_card("V4")
    assert [(e["role"], e["encoder_id"]) for e in card["encoders"]] == [("cnn", CONVNEXT), ("transformer", SWIN)]
    for entry in card["encoders"]:
        assert set(entry) == {
            "role", "encoder_id", "encoder_version", "display_name", "license", "license_id",
            "license_requires_acceptance", "category", "note",
        }
        assert entry["license"] and entry["note"] == "ImageNet-pretrained, not a pathology foundation model"
    assert card["license_notice"] == LICENSE_NOTICE_NC
    assert validate_model_card(card, contract=contract) == []

    # an acceptance-gated encoder (V1) needs the notice too; V2 (Swin, MIT) is the only variant that does not
    v1_contract, v1 = dual_card("V1")
    assert v1["license_notice"] == LICENSE_NOTICE_NC and len(v1["encoders"]) == 1
    v2_contract, v2 = dual_card("V2")
    assert [e["encoder_id"] for e in v2["encoders"]] == [SWIN] and v2["encoders"][0]["license_id"] == "mit"
    assert "license_notice" not in v2
    assert validate_model_card(v2, contract=v2_contract) == []
    assert validate_model_card(v1, contract=v1_contract) == []

    # removing or rewording the notice of a CC-BY-NC card is refused; so is hiding the acceptance flag
    missing = copy.deepcopy(card)
    del missing["license_notice"]
    assert any("license_notice" in e for e in validate_model_card(missing, contract=contract))
    assert any("license_notice" in e for e in validate_model_card(missing))  # even without the contract
    reworded = {**copy.deepcopy(card), "license_notice": "Free to use."}
    assert any("license_notice" in e for e in validate_model_card(reworded, contract=contract))
    hidden = copy.deepcopy(missing)
    hidden["encoders"][0]["license_requires_acceptance"] = False
    assert validate_model_card(hidden, contract=contract)  # the encoders no longer match the checkpoint contract
    assert model_card_module._required_license_notice(hidden["encoders"], None) is None


def test_deployment_requires_protocol_variant():
    contract, card = dual_card("V4", ablation=copy.deepcopy(ABLATION), deployment=copy.deepcopy(DEPLOYMENT))
    assert validate_model_card(card, contract=contract, deployed_variant="V4") == []
    assert validate_model_card(card, contract=contract) == []  # no protocol variant given -> only the literal is checked

    no_selector = copy.deepcopy(card)
    del no_selector["deployment"]["selected_by"]
    assert any("deployment.selected_by" in e for e in validate_model_card(no_selector, contract=contract))
    other_selector = copy.deepcopy(card)
    other_selector["deployment"]["selected_by"] = "results.best_variant"
    assert any("deployment.selected_by" in e for e in validate_model_card(other_selector, contract=contract))

    assert any("deployed_variant" in e for e in validate_model_card(card, contract=contract, deployed_variant="V3"))
    v3_contract, v3 = dual_card("V3", deployment={**copy.deepcopy(DEPLOYMENT), "variant_id": "V3"})
    assert validate_model_card(v3, contract=v3_contract, deployed_variant="V3") == []
    assert any("deployed_variant" in e for e in validate_model_card(v3, contract=v3_contract, deployed_variant="V4"))
    wrong_card = copy.deepcopy(card)
    wrong_card["deployment"]["variant_id"] = "V3"  # a card of the V4 model cannot claim V3
    assert any("deployment.variant_id" in e for e in validate_model_card(wrong_card, contract=contract))
    bad_status = copy.deepcopy(card)
    bad_status["deployment"]["status"] = "champion"
    assert any("deployment.status" in e for e in validate_model_card(bad_status, contract=contract))
    bad_sha = copy.deepcopy(card)
    bad_sha["deployment"]["eval_protocol_sha256"] = "abc"
    assert any("eval_protocol_sha256" in e for e in validate_model_card(bad_sha, contract=contract))

    member = {"status": "ablation_member", "variant_id": "V4", "eval_protocol_sha256": EVAL_PROTOCOL_SHA}
    member_contract, member_card = dual_card("V4", ablation=copy.deepcopy(ABLATION), deployment=member)
    assert validate_model_card(member_card, contract=member_contract, deployed_variant="V3") == []  # not deployed
    no_run = copy.deepcopy(member_card)
    del no_run["ablation"]["run_id"]
    assert any("ablation.run_id" in e for e in validate_model_card(no_run, contract=member_contract))
    no_ablation = copy.deepcopy(member_card)
    no_ablation["ablation"] = None
    assert any("ablation.run_id" in e for e in validate_model_card(no_ablation, contract=member_contract))
    no_variant = copy.deepcopy(member_card)
    del no_variant["deployment"]["variant_id"]
    assert any("deployment.variant_id" in e for e in validate_model_card(no_variant, contract=member_contract))
    with pytest.raises(ValueError, match="deployment.selected_by"):
        dual_card("V4", deployment={k: v for k, v in DEPLOYMENT.items() if k != "selected_by"})
    with pytest.raises(ValueError, match="ablation.run_id"):
        dual_card("V4", deployment=member)  # a member of the ablation needs the ablation block that names its run


def test_single_branch_card_needs_one_encoder():
    v1_contract, v1 = dual_card("V1")
    for encoders in ([], v1["encoders"] * 2):
        broken = copy.deepcopy(v1)
        broken["encoders"] = copy.deepcopy(encoders)
        assert any("encoder entries" in e for e in validate_model_card(broken, contract=v1_contract)), encoders
        assert any("encoder entries" in e for e in validate_model_card(broken)), encoders  # variant V1 alone decides
    v3_contract, v3 = dual_card("V3")
    short = copy.deepcopy(v3)
    short["encoders"] = short["encoders"][:1]
    assert any("encoder entries" in e for e in validate_model_card(short, contract=v3_contract))
    assert any("encoder entries" in e for e in validate_model_card(short))
    assert validate_model_card(v3, contract=v3_contract) == [] and validate_model_card(v3) == []
    v2_contract, v2 = dual_card("V2")
    doubled = copy.deepcopy(v2)
    doubled["encoders"] = doubled["encoders"] * 2
    assert any("encoder entries" in e for e in validate_model_card(doubled, contract=v2_contract))


def test_card_weights_sha_full_64_hex():
    contract, card = dual_card("V4")
    assert len(card["model"]["weights_sha256"]) == 64
    prefix_only = copy.deepcopy(card)
    prefix_only["model"]["weights_sha256"] = card["model"]["weights_sha256_prefix"]
    errors = validate_model_card(prefix_only, contract=contract)
    assert any("model.weights_sha256 must be a 64-character" in e for e in errors), errors
    assert any("model.weights_sha256 must be a 64-character" in e for e in validate_model_card(prefix_only))
    upper = copy.deepcopy(card)
    upper["model"]["weights_sha256"] = card["model"]["weights_sha256"].upper()
    assert validate_model_card(upper, contract=contract)


def test_card_1_0_still_valid(tmp_path):
    contract, card = build_trained()  # a Phase 7 V0-shaped card: no ablation, deployment or notice
    assert card["schema"] == "model-card/1.0"
    assert not {"ablation", "deployment", "license_notice"} & set(card)
    assert "license_id" not in card["encoders"][0] and "fusion" not in card["model"]
    assert validate_model_card(card, contract=contract) == []
    assert load_model_card(write_model_dir(tmp_path / "v0", contract, card)) == card
    # a 1.0 card of a dual-path checkpoint is refused: its licences and encoder count would go unchecked
    dual_contract, dual = dual_card("V4")
    old = copy.deepcopy(dual)
    old["schema"] = "model-card/1.0"
    assert any("model-card/1.1" in e for e in validate_model_card(old, contract=dual_contract))
    # a single-encoder ABMIL given an ablation block gets the 1.1 schema and still validates
    _, with_block = build_trained(ablation=copy.deepcopy(ABLATION))
    assert with_block["schema"] == "model-card/1.1" and with_block["encoders"][0]["license_id"] == "bsd-3-clause"
    assert "license_notice" not in with_block
    assert validate_model_card(with_block, contract=contract) == []


def test_card_note_helpers():
    _, card = dual_card("V4")  # refit weights final_epoch, epochs 39
    refit_note = model_card_module.card_refit_note(card)
    assert refit_note is not None and refit_note.startswith(model_card_module.REFIT_LIMITATION_PREFIX)
    assert "fixed 39 epochs" in refit_note and refit_note in card["limitations"]
    assert model_card_module.card_calibration_note(card) == card["calibration"]["qualification"]
    assert "Temperature scaling" in model_card_module.card_calibration_note(card)
    # a best-epoch refit has no refit sentence; the calibration sentence stays
    _, plain = build_trained()
    assert model_card_module.card_refit_note(plain) is None
    assert model_card_module.card_calibration_note(plain)
    # the synthetic fixture card carries neither
    synthetic = build_synthetic_card(synthetic_contract(), contract_sha256=CONTRACT_SHA)
    assert model_card_module.card_refit_note(synthetic) is None
    assert model_card_module.card_calibration_note(synthetic) is None
    assert model_card_module.card_refit_note({}) is None and model_card_module.card_calibration_note({}) is None
    assert model_card_module.card_refit_note({"limitations": "not a list"}) is None


# --------------------------------------------------------------------------- privacy
@pytest.mark.parametrize(
    "leak",
    [
        "/home/user/data/raw/slide.svs",
        "TCGA-A1-B2C3",
        "0f8fad5b-d9cb-469f-a165-70867728950e",
        "slide_0123456789abcdef",
        "feat_0123456789abcdef",
        "labels.csv",
    ],
)
def test_card_privacy_scan_rejects_paths_barcodes_uuids_internal_ids_allows_ack_urls(leak):
    contract, card = build_trained()
    # The acknowledgement/attribution/gdc_citation URLs, DOIs and the text "TCGA-LUAD" are allowed.
    assert any(url in card["training_data"]["acknowledgement"] for url in ("https://",))
    assert "TCGA-LUAD" in card["training_data"]["attribution"]
    assert "doi:" in card["training_data"]["gdc_citation"]
    assert validate_model_card(card, contract=contract) == []
    for field in URL_FIELDS:
        assert field in card["training_data"]

    leaky = copy.deepcopy(card)
    leaky["training_data"]["label_source"] = f"label text {leak} more"
    errors = validate_model_card(leaky, contract=contract)
    assert any(e.startswith("privacy:") for e in errors), errors
    assert all(leak not in e for e in errors), "the matched text must never be echoed"


def test_card_rejects_url_outside_allowed_fields():
    contract, card = build_trained()
    card["training_data"]["label_source"] = "see https://example.org/labels"
    assert any("URL_OUTSIDE_ALLOWED_FIELD" in e for e in validate_model_card(card, contract=contract))


# --------------------------------------------------------------------------- synthetic
def test_synthetic_card_honesty_level():
    contract = synthetic_contract()
    card = build_synthetic_card(contract, contract_sha256=CONTRACT_SHA)
    assert card["honesty_level"] == "SYNTHETIC-TESTED"
    assert card["cv_estimate"] is None and card["calibration"] is None
    assert "training_data" not in card
    assert card["held_out_test"]["status"] == "not_yet_evaluated"
    assert validate_model_card(card, contract=contract) == []

    claimed = {**card, "honesty_level": "TRAINED-ON-REAL"}
    assert validate_model_card(claimed, contract=contract)

    _, trained_card = build_trained()
    assert validate_model_card({**trained_card, "honesty_level": "SYNTHETIC-TESTED"}, contract=trained_contract())

    with pytest.raises(ValueError):
        build_synthetic_card(trained_contract(), contract_sha256=CONTRACT_SHA)
    with pytest.raises(ValueError):
        build_model_card(
            contract, cv_summary=CV_SUMMARY, calibration=TEMPERATURE, bias=BIAS, cv_manifest=CV_MANIFEST,
            refit_manifest=REFIT_MANIFEST, task=trained_task(), contract_sha256=CONTRACT_SHA,
        )


def test_card_weights_sha_must_equal_contract():
    contract, card = build_trained()
    other = trained_contract(weights_sha256="0" * 64)
    assert any("weights_sha256" in e for e in validate_model_card(card, contract=other))
    card["model"]["weights_sha256_prefix"] = "000000000000"
    assert any("prefix" in e for e in validate_model_card(card, contract=contract))


# --------------------------------------------------------------------------- load
def test_load_model_card_none_when_missing_invalid_or_stale_sha(tmp_path):
    contract, card = build_trained()

    assert load_model_card(tmp_path / "does_not_exist") is None
    empty = tmp_path / "empty"
    empty.mkdir()
    assert load_model_card(empty) is None

    no_card = write_model_dir(tmp_path / "no_card", contract, None)
    assert load_model_card(no_card) is None

    zero = write_model_dir(tmp_path / "zero", contract, None)
    (zero / "model_card.json").write_bytes(b"")
    assert load_model_card(zero) is None

    bad_json = write_model_dir(tmp_path / "bad_json", contract, None)
    (bad_json / "model_card.json").write_text("{not json")
    assert load_model_card(bad_json) is None

    invalid = write_model_dir(tmp_path / "invalid", contract, {**card, "schema": "other/1"})
    assert load_model_card(invalid) is None

    not_a_mapping = write_model_dir(tmp_path / "list", contract, [1, 2, 3])
    assert load_model_card(not_a_mapping) is None

    stale = copy.deepcopy(card)
    stale["model"]["weights_sha256"] = "1" * 64
    stale["model"]["weights_sha256_prefix"] = "1" * 12
    assert load_model_card(write_model_dir(tmp_path / "stale", contract, stale)) is None

    good = write_model_dir(tmp_path / "good", contract, card)
    assert load_model_card(good) == card
    assert load_model_card(str(good)) == card


def test_load_model_card_ignores_unknown_keys(tmp_path):
    contract, card = build_trained()
    future = copy.deepcopy(card)
    future["schema"] = "model-card/1.2"
    future["ablation"] = {"variants": ["V0", "V1"]}
    future["model"]["encoder_license_notice"] = "Licence notice text."
    future["held_out_test"]["evaluated_at"] = "2026-12-01"
    assert validate_model_card(future, contract=contract) == []
    loaded = load_model_card(write_model_dir(tmp_path / "future", contract, future))
    assert loaded == future


def test_model_card_module_is_torch_free():
    code = "import sys, wsi_ai.models.model_card; assert 'torch' not in sys.modules"
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


# --------------------------------------------------------------------------- 1.2: the evaluated held-out block (16-10, D-33)
HELD_OUT_RUN_ID = "20261101-1200_heldout_0123abcd"
HELD_OUT_LIMITATION = "held-out n≈30: wide CIs; cannot rank variants"


def _entry(value, lo, hi, method="stratified bootstrap", reason=None) -> dict:
    return {"value": value, "ci95": [lo, hi], "ci_method": method, "reason": reason}


def _before_after(before, after) -> dict:
    return {"before_t": _entry(*before), "after_t": _entry(*after)}


def evaluated_block(
    weights_sha: str = WEIGHTS_SHA, *, n_patients: int = 30, n_institutions: int = 5, access: int = 1, **overrides
) -> dict:
    """A D-33 evaluated block as ``heldout.held_out_card_block`` builds it (12-hex prefixes, label from wording)."""
    label = wording.held_out_label(n_patients, n_institutions, access)
    block = {
        "status": "evaluated",
        "label": label,
        "text": f"{label}: ROC-AUC 0.84 (95 % CI 0.62-0.96)",
        "test_access_count": access,
        "rerun_count": 0,
        "evaluated_at": "2026-11-01T12:00:00Z",
        "test_run_id": HELD_OUT_RUN_ID,
        "subject_sha256_prefix": "0123456789ab",
        "lock_file_sha256_after_prefix": "fedcba987654",
        "member_id": "V4",
        "member_weights_sha256_prefix": weights_sha[:12],
        "n_patients": n_patients,
        "n_slides": 30,
        "n_institutions": n_institutions,
        "class_counts": {"LUAD": 15, "LUSC": 15},
        "metrics": {
            "roc_auc": _entry(0.84, 0.62, 0.96),
            "balanced_accuracy": _entry(0.77, 0.58, 0.9),
            "accuracy": {**_entry(0.77, 0.59, 0.88, "Wilson score interval"), "wilson95": [0.59, 0.88]},
            "macro_f1": _entry(0.76, 0.55, 0.89),
            "pr_auc": {"LUAD": _entry(0.83, 0.6, 0.95), "LUSC": _entry(0.82, 0.58, 0.95)},
            "brier": _before_after((0.2, 0.1, 0.3), (0.19, 0.09, 0.29)),
            "nll": _before_after((0.6, 0.4, 0.8), (0.55, 0.35, 0.75)),
            "ece_em5": _before_after((0.12, 0.05, 0.2), (0.1, 0.04, 0.18)),
            "ece_ew10": _before_after((0.13, 0.06, 0.21), (0.11, 0.05, 0.19)),
        },
        "calibration_note": "T fitted on pooled CV out-of-fold logits, never on the test",
        "comparison_note": "Descriptive only: the held-out set is too small to rank variants.",
        "small_n_note": "30 patients: intervals are wide; differences between variants cannot be resolved.",
        "shortcut_review": None,
        "attention_checks": None,
        "attention_checks_reason": "attention checks ran on another weights file",
    }
    block.update(overrides)
    return block


def saved_dual_card(tmp_path: Path, variant: str = "V4") -> tuple[CheckpointContract, dict, Path]:
    """A saved dual-path checkpoint, its 1.1 card (real weights sha and contract sha) and the model directory."""
    contract = dual_trained_contract(variant)
    models = tmp_path / "models"
    contract = save_checkpoint(models / contract.model_id, contract, DualPathABMIL(dual_config(variant)))
    directory = models / contract.model_id
    contract_sha = hashlib.sha256((directory / "checkpoint.json").read_bytes()).hexdigest()
    card = build_dual(contract, variant, contract_sha256=contract_sha)
    return contract, card, directory


def test_apply_held_out_results_sets_evaluated_block_v1_2(tmp_path):
    """Tracer (EVV-03): a dual-path 1.1 card plus an evaluated block is a loadable, evaluated 1.2 card."""
    contract, card, directory = saved_dual_card(tmp_path)
    assert card["schema"] == MODEL_CARD_SCHEMA_1_1
    before = copy.deepcopy(card)
    block = evaluated_block(contract.weights_sha256)

    updated = apply_held_out_results(card, block)

    assert card == before and updated is not card, "the input card is never mutated"
    assert updated["schema"] == MODEL_CARD_SCHEMA_1_2 == "model-card/1.2"
    assert updated["held_out_test"] == block and updated["held_out_test"] is not block
    assert "held_out_test" not in updated["metrics"], "the block is the top-level key, not metrics.held_out_test (C1)"
    assert {"status", "text", "test_access_count"} <= set(updated["held_out_test"])  # keys existing consumers read
    assert updated["held_out_test"]["label"].startswith(wording.HELD_OUT_LABEL_PREFIX)
    assert HELD_OUT_RUN_ID_PATTERN.fullmatch(updated["held_out_test"]["test_run_id"])
    assert "not yet evaluated" not in updated["honesty_note"] and "held-out" in updated["honesty_note"]
    assert updated["limitations"].count(HELD_OUT_LIMITATION) == 1
    assert updated["limitations"][: len(card["limitations"])] == card["limitations"]
    assert validate_model_card(updated, contract=contract) == []

    (directory / "model_card.json").write_text(json.dumps(updated))
    loaded = load_model_card(directory)
    assert loaded == updated
    assert loaded["schema"] == "model-card/1.2" and loaded["held_out_test"]["status"] == "evaluated"


@pytest.mark.parametrize("variant", ["V1", "V4"])
def test_model_card_1_2_dual_path_validates_and_loads(tmp_path, variant):
    """C2: the 1.1 gates accept 1.2, so a 1.2 dual-path card (not yet evaluated, then evaluated) still loads."""
    contract, card, directory = saved_dual_card(tmp_path, variant)
    as_1_2 = {**copy.deepcopy(card), "schema": MODEL_CARD_SCHEMA_1_2}
    assert validate_model_card(as_1_2, contract=contract) == []
    (directory / "model_card.json").write_text(json.dumps(as_1_2))
    assert load_model_card(directory) == as_1_2

    evaluated = apply_held_out_results(card, evaluated_block(contract.weights_sha256))
    (directory / "model_card.json").write_text(json.dumps(evaluated))
    assert load_model_card(directory) == evaluated
    # the 1.1 dual-path rules still bite at 1.2: a dual-path card without its licence notice does not load
    broken = copy.deepcopy(evaluated)
    del broken["license_notice"]
    if any(entry["license_requires_acceptance"] for entry in broken["encoders"]):
        assert validate_model_card(broken, contract=contract)
        (directory / "model_card.json").write_text(json.dumps(broken))
        assert load_model_card(directory) is None


# --------------------------------------------------------------------------- 1.2 validation rules (D-33, R-29, T-16-23..26)
V0_SHAPE_FIXTURE = Path(__file__).parent / "fixtures" / "model_card_v0_shape.json"


def v0_evaluated_card(**block_overrides) -> tuple[CheckpointContract, dict]:
    """A V0 (single-encoder, 1.0-shaped) card moved to 1.2 with an evaluated block bound to its weights."""
    contract, card = build_trained()
    return contract, apply_held_out_results(card, evaluated_block(contract.weights_sha256, **block_overrides))


def _set_path(block: dict, path: tuple[str, ...], value) -> None:
    node = block
    for key in path[:-1]:
        node = node[key]
    node[path[-1]] = value


def test_evaluated_block_baseline_validates():
    contract, card = v0_evaluated_card()
    assert card["schema"] == "model-card/1.2"
    assert validate_model_card(card, contract=contract) == []
    assert validate_model_card(card) == []


@pytest.mark.parametrize(
    ("path", "value", "needle"),
    [
        (("test_access_count",), 0, "test_access_count >= 1"),
        (("metrics", "roc_auc", "ci95"), [0.6], "held_out_test.metrics.roc_auc.ci95"),
        (("metrics", "roc_auc", "ci95"), None, "held_out_test.metrics.roc_auc.ci95"),
        (("metrics", "pr_auc", "LUSC", "ci95"), [0.5, 0.6, 0.7], "held_out_test.metrics.pr_auc.LUSC.ci95"),
        (("metrics", "ece_em5", "after_t", "ci95"), [0.1, "x"], "held_out_test.metrics.ece_em5.after_t.ci95"),
        (("label",), "Held-out test (site-disjoint; 30 patients, 5 institutions; test accessed 1 time(s))", "label"),
        (("label",), None, "label"),
        (("n_patients",), 0, "n_patients"),
        (("n_patients",), True, "n_patients"),
        (("test_run_id",), "20261101-1200_heldout_0123abcdx", "test_run_id"),
        (("test_run_id",), "heldout_run", "test_run_id"),
        (("member_weights_sha256_prefix",), "0" * 12, "member_weights_sha256_prefix"),
        (("member_weights_sha256_prefix",), None, "member_weights_sha256_prefix"),
        (("subject_sha256_prefix",), "a" * 64, "subject_sha256_prefix"),
    ],
)
def test_evaluated_block_requires_access_ci_and_label(path, value, needle):
    contract, card = v0_evaluated_card()
    _set_path(card["held_out_test"], path, value)
    errors = validate_model_card(card, contract=contract)
    assert any(needle in error for error in errors), errors
    assert errors and all(isinstance(error, str) for error in errors)


def test_evaluated_block_metric_without_value_needs_no_ci():
    contract, card = v0_evaluated_card()
    card["held_out_test"]["metrics"]["pr_auc"]["LUAD"] = {
        "value": None, "ci95": None, "ci_method": None, "reason": "one class absent from the test set",
    }
    assert validate_model_card(card, contract=contract) == []


def test_evaluated_block_of_another_weights_file_is_refused(tmp_path):
    """T-16-23: a block bound to other weights never loads next to this checkpoint."""
    contract, card = v0_evaluated_card()
    other = apply_held_out_results(card, evaluated_block("0" * 64))
    assert any("member_weights_sha256_prefix" in e for e in validate_model_card(other, contract=contract))
    assert load_model_card(write_model_dir(tmp_path / "other", contract, other)) is None
    assert load_model_card(write_model_dir(tmp_path / "own", contract, card)) == card


def test_default_held_out_label_and_text_pass_validation_and_privacy_scan():
    label = wording.held_out_label(30, 5, 1)
    text = (
        "Held-out test (site-disjoint; 30 patients, 5 institutions; test accessed 1 time(s)): "
        "ROC-AUC 0.84 (95 % CI 0.62–0.96)"
    )
    contract, card = v0_evaluated_card(label=label, text=text)
    assert card["held_out_test"]["label"].startswith("held-out estimate")
    assert validate_model_card(card, contract=contract) == []
    assert scan_public_payload(card, url_fields=URL_FIELDS, forbid_internal_ids=True) == []
    # the placeholder form of the CONTEXT example passes too
    placeholder_text = (
        "Held-out test (site-disjoint; 30 patients, 5 institutions; test accessed 1 time(s)): "
        "ROC-AUC 0.xx (95 % CI a–b)"
    )
    _, placeholder = v0_evaluated_card(text=placeholder_text)
    assert validate_model_card(placeholder) == []


@pytest.mark.parametrize(
    "leak",
    [
        "TCGA-A1-B2C3",
        "0f8fad5b-d9cb-469f-a165-70867728950e",
        "data/eval_locks/test_access.json",
        "see attention.h5 for the map",
        "slide_0123456789abcdef",
        "inf_0123456789abcdef",
    ],
)
@pytest.mark.parametrize("field", ["text", "comparison_note", "label"])
def test_held_out_block_rejects_barcodes_uuids_paths_internal_ids(leak, field):
    contract, card = v0_evaluated_card()
    block = card["held_out_test"]
    block[field] = f"{block[field]} {leak}"
    errors = validate_model_card(card, contract=contract)
    assert any("held_out_test" in e for e in errors if e.startswith("privacy:")), errors
    assert all(leak not in e for e in errors), "the matched text must never be echoed"


@pytest.mark.parametrize("phrase", ["evaluated once", "Evaluated  Once", "this was evaluated\nonce"])
def test_evaluated_once_rejected_when_access_count_gt_1(phrase):
    note = f"The test set was {phrase}."
    contract, once_card = v0_evaluated_card(comparison_note=note)
    assert validate_model_card(once_card, contract=contract) == [], "count 1: the card validator accepts the phrase"
    contract, twice = v0_evaluated_card(access=2, rerun_count=1, comparison_note=note)
    errors = validate_model_card(twice, contract=contract)
    assert any("evaluated once" in e for e in errors), errors
    # anywhere in the block, including nested strings
    contract, nested = v0_evaluated_card(access=3)
    nested["held_out_test"]["metrics"]["roc_auc"]["reason"] = f"{phrase}"
    assert any("evaluated once" in e for e in validate_model_card(nested, contract=contract))
    # a clean count-2 block validates and its label counts the accesses
    contract, clean = v0_evaluated_card(access=2, rerun_count=1)
    assert "test accessed 2 time(s)" in clean["held_out_test"]["label"]
    assert validate_model_card(clean, contract=contract) == []


def test_model_card_1_0_and_1_1_still_validate(tmp_path):
    # build_model_card is unchanged: 1.0 for a V0 contract, 1.1 for a dual-path one, never 1.2
    contract, v0 = build_trained()
    assert v0["schema"] == "model-card/1.0" and validate_model_card(v0, contract=contract) == []
    dual_contract, dual = dual_card("V4")
    assert dual["schema"] == "model-card/1.1" and validate_model_card(dual, contract=dual_contract) == []
    # the real-V0-shaped fixture (no run_honesty_levels, 1.0) validates with and without a contract
    fixture = json.loads(V0_SHAPE_FIXTURE.read_text(encoding="utf-8"))
    assert fixture["schema"] == "model-card/1.0" and "run_honesty_levels" not in fixture["provenance"]
    assert validate_model_card(fixture) == []
    # a legacy (1.0/1.1) card with the minimal evaluated status keeps validating; the D-33 rules are for 1.2
    legacy = copy.deepcopy(v0)
    legacy["held_out_test"] = {"status": "evaluated", "text": "evaluated", "test_access_count": 1}
    assert validate_model_card(legacy, contract=contract) == []
    # and they load next to their checkpoints
    assert load_model_card(write_model_dir(tmp_path / "v0", contract, v0)) == v0


def test_apply_held_out_results_v0_1_0_and_v4_1_1_to_1_2(tmp_path):
    # V0: the real 1.0 shape, with no provenance.run_honesty_levels (Phase 7 card)
    contract, card = build_trained()
    del card["provenance"]["run_honesty_levels"]
    assert card["schema"] == "model-card/1.0" and validate_model_card(card, contract=contract) == []
    block = evaluated_block(contract.weights_sha256)
    once = apply_held_out_results(card, block)
    twice = apply_held_out_results(once, block)
    assert twice == once, "applying the same block twice changes nothing more"
    assert once["schema"] == "model-card/1.2" and once["model"]["weights_sha256"] == WEIGHTS_SHA
    assert len(once["limitations"]) == len(card["limitations"]) + 1
    assert once["limitations"].count(HELD_OUT_LIMITATION) == 1
    assert "encoders" in once and "license_id" not in once["encoders"][0] and "fusion" not in once["model"]
    assert validate_model_card(once, contract=contract) == []
    v0_dir = write_model_dir(tmp_path / "v0", contract, once)
    assert load_model_card(v0_dir) == once

    # the real-V0-shaped fixture reaches 1.2 too (no contract: its placeholder weights are "a" * 64)
    fixture = json.loads(V0_SHAPE_FIXTURE.read_text(encoding="utf-8"))
    moved = apply_held_out_results(fixture, evaluated_block("a" * 64))
    assert moved["schema"] == "model-card/1.2" and validate_model_card(moved) == []

    # V4: a 1.1 dual-path card
    v4_contract, v4_card, v4_dir = saved_dual_card(tmp_path, "V4")
    v4_block = evaluated_block(v4_contract.weights_sha256)
    v4_once = apply_held_out_results(v4_card, v4_block)
    v4_twice = apply_held_out_results(v4_once, v4_block)
    assert v4_twice == v4_once
    assert v4_once["schema"] == "model-card/1.2" and v4_once["model"]["weights_sha256"] == v4_contract.weights_sha256
    assert len(v4_once["limitations"]) == len(v4_card["limitations"]) + 1
    assert v4_once["deployment"] == v4_card["deployment"] and v4_once["license_notice"] == LICENSE_NOTICE_NC
    (v4_dir / "model_card.json").write_text(json.dumps(v4_twice))
    assert load_model_card(v4_dir) == v4_twice


# --------------------------------------------------------------------------- 1.2: the attention block (16-30, D-23, D-33)
def _attention_leaf_fixture(value, lo=None, hi=None, reason=None) -> dict:
    return {"value": value, "ci95": None if lo is None else [lo, hi], "reason": reason}


def attention_block(*, new_keys: bool) -> dict:
    """An ``attention_checks`` mapping in the 16-02 shape, plus the four additive keys when ``new_keys``."""
    block = {
        "randomisation_median_rho": _attention_leaf_fixture(0.31, 0.2, 0.42),
        "deletion_d_q10": _attention_leaf_fixture(0.03, 0.0, 0.07),
        "fold_stability_median_rho": _attention_leaf_fixture(0.4, 0.3, 0.5),
        "caveat": "Attention is an association with the model output, not a localisation of tissue.",
    }
    if new_keys:
        block.update(
            randomisation_stage="instance_encoder",
            randomisation_level="encoder_and_head",
            attention_uv_median_rho=_attention_leaf_fixture(0.55, 0.45, 0.66),
            attention_uv_level="attention_head",
        )
    return block


def attention_card(attention, **extra) -> tuple[CheckpointContract, dict]:
    contract, card = v0_evaluated_card()
    held_out = card["held_out_test"]
    held_out["attention_checks"] = attention
    held_out.pop("attention_checks_reason", None)
    held_out.update(extra)
    return contract, card


def _attention_errors(attention, **extra) -> list[str]:
    contract, card = attention_card(attention, **extra)
    return validate_model_card(card, contract=contract)


NEW_ATTENTION_KEYS = ("randomisation_stage", "randomisation_level", "attention_uv_median_rho", "attention_uv_level")


def test_evaluated_block_attention_old_shape_still_validates():
    assert _attention_errors(attention_block(new_keys=False)) == []


def test_evaluated_block_attention_new_keys_validate():
    assert _attention_errors(attention_block(new_keys=True)) == []
    block = attention_block(new_keys=True)
    block["attention_uv_median_rho"] = _attention_leaf_fixture(None, reason="the attention_uv stage was not run for V4")
    assert _attention_errors(block) == []


@pytest.mark.parametrize("keep", [(), ("randomisation_stage",), ("randomisation_stage", "randomisation_level"), NEW_ATTENTION_KEYS[1:]])
def test_evaluated_block_attention_keys_all_or_none(keep):
    block = attention_block(new_keys=True)
    for key in NEW_ATTENTION_KEYS:
        if key not in keep:
            del block[key]
    errors = _attention_errors(block)
    if len(keep) == 0:
        assert errors == []
        return
    missing = [key for key in NEW_ATTENTION_KEYS if key not in keep]
    assert errors and all(any(key in error for error in errors) for key in missing), errors
    assert any("held_out_test.attention_checks" in error for error in errors)


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("randomisation_stage", "attention_uv"),
        ("randomisation_level", "attention_head"),
        ("randomisation_level", "other"),
        ("attention_uv_level", "encoder_and_head"),
    ],
)
def test_evaluated_block_attention_level_must_be_preregistered(key, value):
    block = attention_block(new_keys=True)
    block[key] = value
    errors = _attention_errors(block)
    assert any(f"held_out_test.attention_checks.{key}" in error for error in errors), errors


@pytest.mark.parametrize("leaf", ["randomisation_median_rho", "attention_uv_median_rho", "deletion_d_q10", "fold_stability_median_rho"])
@pytest.mark.parametrize("ci", [None, [0.1], [0.1, "x"], [0.1, 0.2, 0.3]])
def test_evaluated_block_attention_leaf_needs_ci_when_valued(leaf, ci):
    block = attention_block(new_keys=True)
    block[leaf]["ci95"] = ci
    errors = _attention_errors(block)
    assert any(f"held_out_test.attention_checks.{leaf}.ci95" in error for error in errors), errors
    block[leaf] = _attention_leaf_fixture(None, reason="not run")
    assert _attention_errors(block) == []
    block[leaf] = "0.3"
    assert any(f"held_out_test.attention_checks.{leaf}" in error for error in _attention_errors(block))


def test_evaluated_block_attention_null_needs_reason():
    contract, card = attention_card(None, attention_checks_reason="attention checks ran on another weights file")
    assert validate_model_card(card, contract=contract) == []
    for reason in (None, "", "   ", 3):
        contract, card = attention_card(None)
        if reason is not None:
            card["held_out_test"]["attention_checks_reason"] = reason
        errors = validate_model_card(card, contract=contract)
        assert any("held_out_test.attention_checks_reason" in error for error in errors), (reason, errors)
    for caveat in ("", "  ", None):
        block = attention_block(new_keys=True)
        block["caveat"] = caveat
        errors = _attention_errors(block)
        assert any("held_out_test.attention_checks.caveat" in error for error in errors), (caveat, errors)
    block = attention_block(new_keys=True)
    del block["caveat"]
    assert any("held_out_test.attention_checks.caveat" in error for error in _attention_errors(block))
    assert any("held_out_test.attention_checks must be" in error for error in _attention_errors("none"))

