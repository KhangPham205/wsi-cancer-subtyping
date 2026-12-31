"""Phase 3 AI analysis API: validation, unavailable states, and job orchestration.

End-to-end tests run the REAL worker subprocess with the real ResNet-50
encoder (skipped if its weights are not installed) on a synthetic pyramidal
TIFF. The only checkpoints involved are randomly initialized SYNTHETIC
fixtures, accepted solely because these tests enable
``allow_synthetic_models``; their outputs are not predictions of anything.
"""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import pytest
from app.core.config import Settings
from app.main import create_app
from fastapi.testclient import TestClient
from wsi_ai.features.encoder_specs import DEFAULT_ENCODER_ID, encoder_availability, get_encoder_spec

REPO_ROOT = Path(__file__).resolve().parents[3]
REAL_WEIGHTS = REPO_ROOT / "data" / "models" / "encoders"
HAS_WEIGHTS = encoder_availability(get_encoder_spec(DEFAULT_ENCODER_ID), REAL_WEIGHTS)["available"]
requires_weights = pytest.mark.skipif(not HAS_WEIGHTS, reason="ResNet-50 encoder weights not installed")
MODEL_UNAVAILABLE = "Model unavailable — training/checkpoint required."
ROI_16 = {"x": 0, "y": 0, "width": 1024, "height": 1024}


def save_extraction(client, slide_id, roi=ROI_16):
    resp = client.post(
        f"/api/slides/{slide_id}/patches/extract",
        json={"extraction": {"resolution_mode": "native_level", "native_level": 0}, "roi": roi},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["extraction_id"]


def wait_job(client, job_id, timeout=300):
    deadline = time.time() + timeout
    while time.time() < deadline:
        job = client.get(f"/api/jobs/{job_id}").json()
        if job["status"] in ("completed", "failed"):
            return job
        time.sleep(0.25)
    raise AssertionError(f"job {job_id} did not finish: {job}")


def make_client(settings: Settings):
    return TestClient(create_app(settings))


def ai_settings(tmp_path, data_dir, **kw) -> Settings:
    # Delegates to the one test builder (14-01 D-17); the reviewed read-only
    # REAL_WEIGHTS exception is passed explicitly (never the factory default).
    from tests.settings_factory import make_test_settings

    base = dict(
        encoder_weights_dir=REAL_WEIGHTS,
        ai_device="cpu", ai_num_workers=0, ai_batch_size=8,
    )
    base.update(kw)
    return make_test_settings(tmp_path, data_dir, **base)


def write_synthetic_checkpoint(models_dir: Path, client, slide_id, extraction_id, *, model_id="synthetic_abmil",
                               provenance="synthetic_test_fixture", output_size=256):
    """Randomly initialized ABMIL whose contract matches the saved manifest + real encoder."""
    import torch
    from wsi_ai.features.feature_store import FEATURE_ALGORITHM, FEATURE_ALGORITHM_VERSION
    from wsi_ai.models.abmil import ABMIL, ABMILConfig
    from wsi_ai.models.checkpoint import CheckpointContract, save_checkpoint, software_versions

    spec = get_encoder_spec(DEFAULT_ENCODER_ID)
    torch.manual_seed(0)
    contract = CheckpointContract(
        model_id=model_id, model_version="0.0.0-synthetic", architecture="abmil",
        model_config=ABMILConfig(in_dim=1024, num_classes=2).to_dict(),
        task={"task_id": "synthetic_task", "task_name": "Synthetic plumbing test",
              "label_mapping": {"synthetic_a": 0, "synthetic_b": 1}, "num_classes": 2, "prediction_unit": "slide"},
        embedding_dim=1024,
        encoder={"encoder_id": spec.encoder_id, "encoder_version": spec.encoder_version,
                 "encoder_weights_sha256": encoder_availability(spec, REAL_WEIGHTS)["weights_sha256"] or "x",
                 "preprocessing_fingerprint": spec.preprocessing.fingerprint()},
        patch_extraction={"resolution_mode": "native_level", "output_width": output_size,
                          "output_height": output_size, "target_mpp_x": None, "target_mpp_y": None,
                          "native_level": 0},
        feature_algorithm={"name": FEATURE_ALGORITHM, "version": FEATURE_ALGORITHM_VERSION},
        training={"note": "randomly initialized synthetic fixture"}, software=software_versions(),
        provenance=provenance,
    )
    save_checkpoint(models_dir / model_id, contract, ABMIL(ABMILConfig.from_dict(contract.model_config)))


# --------------------------------------------------------------------------- validation / unavailable
class TestUnavailableStates:
    def test_catalogues_without_weights_or_models(self, client):
        encoders = client.get("/api/encoders").json()
        assert encoders[0]["encoder_id"] == DEFAULT_ENCODER_ID
        assert encoders[0]["available"] is False and "not installed" in encoders[0]["unavailable_reason"]
        assert encoders[0]["category"] == "ImageNet-pretrained engineering baseline"
        assert client.get("/api/models").json() == []

    def test_analysis_status_without_patch_data(self, client, slide_id):
        s = client.get(f"/api/slides/{slide_id}/analysis-status").json()
        assert s["patch_extractions"] == [] and s["feature_caches"] == [] and s["models"] == []
        assert s["model_unavailable_message"] == MODEL_UNAVAILABLE

    def test_patch_extraction_listing(self, client, slide_id):
        ext = save_extraction(client, slide_id)
        items = client.get(f"/api/slides/{slide_id}/patch-extractions").json()
        assert [i["extraction_id"] for i in items] == [ext]
        assert items[0]["status"] == "ready" and items[0]["patch_count"] == 16
        assert "output_dir" not in items[0] and "/" not in str(items[0].get("extraction_config"))

    def test_stale_patch_data_is_flagged(self, client, slide_id, wsi_path):
        ext = save_extraction(client, slide_id)
        os.utime(wsi_path, ns=(1, 1))
        items = client.get(f"/api/slides/{slide_id}/patch-extractions").json()
        assert items[0]["status"] == "stale"
        r = client.post(f"/api/slides/{slide_id}/features/extract", json={"extraction_id": ext})
        assert r.status_code == 409 and r.json()["error"]["code"] == "stale_patch_manifest"

    def test_feature_extraction_requires_saved_manifest(self, client, slide_id):
        r = client.post(f"/api/slides/{slide_id}/features/extract", json={"extraction_id": "ext_" + "0" * 16})
        assert r.status_code == 404 and r.json()["error"]["code"] == "patch_manifest_not_found"

    def test_feature_extraction_encoder_unavailable(self, client, slide_id):
        ext = save_extraction(client, slide_id)
        r = client.post(f"/api/slides/{slide_id}/features/extract", json={"extraction_id": ext})
        assert r.status_code == 409 and r.json()["error"]["code"] == "encoder_unavailable"

    def test_unknown_encoder(self, client, slide_id):
        ext = save_extraction(client, slide_id)
        r = client.post(f"/api/slides/{slide_id}/features/extract", json={"extraction_id": ext, "encoder_id": "uni"})
        assert r.status_code == 422 and r.json()["error"]["code"] == "unknown_encoder"

    @pytest.mark.parametrize("body", [
        {"extraction_id": "../../etc"},
        {"extraction_id": "ext_" + "0" * 16, "batch_size": 100000},
        {"extraction_id": "ext_" + "0" * 16, "device": "tpu"},
    ])
    def test_request_validation(self, client, slide_id, body):
        assert client.post(f"/api/slides/{slide_id}/features/extract", json=body).status_code == 422

    def test_predict_without_model_is_honest(self, client, slide_id):
        ext = save_extraction(client, slide_id)
        r = client.post(f"/api/slides/{slide_id}/predict", json={"extraction_id": ext, "model_id": "any_model"})
        assert r.status_code == 404
        assert r.json()["error"]["code"] == "model_unavailable"
        assert MODEL_UNAVAILABLE in r.json()["error"]["detail"]

    @pytest.mark.parametrize("model_id", ["../secret", "/abs/path", "a b"])
    def test_model_id_is_not_a_path(self, client, slide_id, model_id):
        body = {"extraction_id": "ext_" + "0" * 16, "model_id": model_id}
        assert client.post(f"/api/slides/{slide_id}/predict", json=body).status_code == 422

    def test_unknown_ids(self, client, slide_id):
        assert client.get("/api/jobs/job_0000000000000000").status_code == 404
        assert client.get("/api/jobs/not-a-job").status_code == 404
        assert client.get("/api/inference/inf_0000000000000000").status_code == 404
        assert client.get(f"/api/slides/{slide_id}/features/feat_0000000000000000").status_code == 404
        assert client.get("/api/slides/slide_0000000000000000/analysis-status").status_code == 404


def test_synthetic_checkpoints_hidden_from_real_api(tmp_path, data_dir, wsi_path):
    settings = ai_settings(tmp_path, data_dir)
    with make_client(settings) as c:
        sid = c.get("/api/slides").json()[0]["slide_id"]
        ext = save_extraction(c, sid)
        write_synthetic_checkpoint(settings.models_dir, c, sid, ext)
        assert c.get("/api/models").json() == []
        r = c.post(f"/api/slides/{sid}/predict", json={"extraction_id": ext, "model_id": "synthetic_abmil"})
        assert r.status_code == 404 and r.json()["error"]["code"] == "model_unavailable"


# --------------------------------------------------------------------------- Phase 7: card summary (D-33)
TRAINED_MODEL_ID = "tcga_nsclc_v0_abmil_resnet50trunc_v1"
CARD_WEIGHTS_SHA = "a" * 64
_CARD_CV = {
    "cv_run_id": "20260901T000000Z_cv-v0_abcd1234", "cv_split_sha256": "d" * 64, "test_set_sha256": "e" * 64,
    "eval_protocol_sha256": "f" * 64, "grouping": "site", "n_folds": 5, "n_repeats": 3,
    "label": "model-selection estimate",
    "summary": {"roc_auc": {"mean": 0.9, "sd": 0.02, "ci95": [0.88, 0.92], "ci_method": "t"}},
    "lr_selection": {"pilot_run_id": "20260820T000000Z_pilot-g_01234567", "learning_rate": 0.0003},
}
_CARD_CALIBRATION = {
    "method": "temperature", "temperature": 1.3, "fitted_on": "pooled_oof_logits", "n_predictions": 4500,
    "repeats": 3, "log_t_bounds": [-3.0, 3.0], "source_run_id": _CARD_CV["cv_run_id"],
    "after_crossfit": {"brier": 0.1, "ece_em5": 0.03, "nll": 0.3}, "note": "Fitted on pooled out-of-fold logits.",
}


def _card_task():
    from wsi_ai.datasets import tcga_nsclc
    from wsi_ai.tasks.task_config import TaskConfig

    return TaskConfig.from_dict({
        "task_id": tcga_nsclc.TASK_ID, "task_name": "NSCLC histological subtype: LUAD vs LUSC",
        "label_mapping": {"LUAD": 0, "LUSC": 1}, "label_source": "GDC cases metadata (Data Release 0.0)",
        "dataset": {
            "name": "tcga_nsclc_luad_lusc_v1", "source": "NCI Genomic Data Commons", "gdc_data_release": "0.0",
            "dbgap_accession": "phs000000",
            "counts": {"patients": 900, "slides": 1000, "per_class": {"LUAD": 450, "LUSC": 450},
                       "institutions": {"selected": 40, "test": 8, "dev": 32}},
            "cohort_id": "cohort_" + "0" * 16, "label_csv_sha256": "a" * 64,
            "selection_manifest_sha256": "b" * 64, "selection_config_fingerprint": "c" * 16,
            "synthetic": True, "selection_manifest": "../../data/raw/x.csv",
        },
        "class_display_names": tcga_nsclc.CLASS_DISPLAY_NAMES,
    })


def write_trained_model_dir(models_dir: Path, *, model_id: str = TRAINED_MODEL_ID, with_card: bool = True) -> Path:
    """A trained-provenance registry entry (checkpoint.json + model_card.json, no weights file).

    Synthetic summaries only; nothing here is a result of any model. The registry and the card reader
    parse the contract JSON, so no PyTorch is needed.
    """
    import json

    from wsi_ai.models.checkpoint import PROVENANCE_TRAINED, CheckpointContract
    from wsi_ai.models.model_card import build_model_card

    contract = CheckpointContract(
        model_id=model_id, model_version="1.0.0", architecture="abmil",
        model_config={"in_dim": 32, "num_classes": 2, "hidden_dim": 16, "attention_dim": 8, "dropout": 0.25,
                      "gated": True},
        task={"task_id": "tcga_nsclc_luad_lusc", "task_name": "NSCLC histological subtype: LUAD vs LUSC",
              "label_mapping": {"LUAD": 0, "LUSC": 1}, "num_classes": 2, "prediction_unit": "slide"},
        embedding_dim=32,
        encoder={"encoder_id": "resnet50_trunc_imagenet", "encoder_version": "1.0.0",
                 "encoder_weights_sha256": "c" * 64, "preprocessing_fingerprint": "527fffca099d25b1"},
        patch_extraction={"resolution_mode": "native_level", "output_width": 256, "output_height": 256,
                          "target_mpp_x": None, "target_mpp_y": None, "native_level": 0},
        feature_algorithm={"name": "frozen_encoder_patch_features", "version": "1.0.0"},
        training={"cv": dict(_CARD_CV), "refit": {"train_n": 800, "inner_val_n": 100, "best_epoch": 17,
                                                  "stopped_early": True, "seed": 7}},
        software={"python": "3.12.0"}, provenance=PROVENANCE_TRAINED, weights_sha256=CARD_WEIGHTS_SHA,
        calibration=dict(_CARD_CALIBRATION),
    )
    assert contract.validate() == []
    directory = models_dir / model_id
    directory.mkdir(parents=True)
    (directory / "checkpoint.json").write_text(json.dumps(contract.to_dict()))
    if with_card:
        card = build_model_card(
            contract,
            cv_summary={"label": "model-selection estimate", "n_patients": 900, "n_slides": 1000,
                        "metrics": {"roc_auc": {"mean": 0.9, "sd": 0.02, "ci95": [0.88, 0.92], "ci_method": "t",
                                                "n": 15}},
                        "pooled_oof": {"roc_auc": 0.89}},
            calibration={"temperature": 1.3, "at_bound": False, "per_repeat_t": [1.3, 1.3, 1.3],
                         "before": {"brier": 0.12, "ece_em5": 0.06, "nll": 0.4},
                         "after_crossfit": {"brier": 0.1, "ece_em5": 0.03, "nll": 0.3, "n_fits": 45,
                                            "n_fits_at_bound": 0},
                         "transfer_note": "T is fitted on cross-validation logits and applied to the refit model."},
            bias={"site_probe": {"auc": 0.7}, "scanner_probe": {"auc": 0.6}, "confounder_baselines": {},
                  "flags": []},
            cv_manifest={"run_id": _CARD_CV["cv_run_id"], "git": {"commit": "1234567", "dirty": False},
                         "test_access_count": 0, "honesty_level": "TRAINED-ON-REAL"},
            refit_manifest={"run_id": "20260905T000000Z_refit-v0_89abcdef",
                            "git": {"commit": "1234567", "dirty": False}, "software": {"python": "3.12.0"},
                            "config": {"path": "experiments/configs/refit.yaml", "sha256": "9" * 64},
                            "variant": "V0", "test_access_count": 0, "honesty_level": "TRAINED-ON-REAL"},
            task=_card_task(), contract_sha256="b" * 64,
        )
        (directory / "model_card.json").write_text(json.dumps(card))
    return directory


def _json_keys(node) -> set[str]:
    if isinstance(node, dict):
        return set(node) | {k for v in node.values() for k in _json_keys(v)}
    if isinstance(node, list):
        return {k for v in node for k in _json_keys(v)}
    return set()


CARD_FIELDS = ("variant", "honesty_level", "held_out_test_status", "cv_estimate", "calibration_method",
               "scope_statement")


def test_models_list_exposes_card_summary(client, settings):
    import json

    from wsi_ai.models.model_card import SCOPE_STATEMENT_EN

    directory = write_trained_model_dir(settings.models_dir)
    (entry,) = client.get("/api/models").json()
    assert entry["model_id"] == TRAINED_MODEL_ID and entry["status"] == "available"
    assert entry["variant"] == "V0"
    assert entry["honesty_level"] == "TRAINED-ON-REAL"
    assert entry["held_out_test_status"] == "not_yet_evaluated"
    assert entry["cv_estimate"] == {"metric": "roc_auc", "mean": 0.9, "ci95": [0.88, 0.92],
                                    "label": "model-selection estimate"}
    assert entry["calibration_method"] == "temperature"
    assert entry["scope_statement"] == SCOPE_STATEMENT_EN
    assert "calibrated" not in _json_keys(entry)  # R-30: calibrated-ness is decided by model_confidence only
    body = json.dumps(entry)
    assert "model_card" not in body and "weights_sha256" not in body and str(settings.models_dir) not in body

    card_path = directory / "model_card.json"
    card = json.loads(card_path.read_text())
    card["model"]["weights_sha256"] = "9" * 64  # a card for some other checkpoint
    card_path.write_text(json.dumps(card))
    (stale,) = client.get("/api/models").json()
    assert stale["status"] == "available"
    assert all(stale[name] is None for name in CARD_FIELDS)


def test_models_without_card_have_null_card_fields(client, settings):
    write_trained_model_dir(settings.models_dir, with_card=False)
    (entry,) = client.get("/api/models").json()
    assert entry["status"] == "available" and all(entry[name] is None for name in CARD_FIELDS)


# --------------------------------------------------------------------------- Phase 20E-01: readable model names
M1_TEST_MODEL_ID = "refit_m1_test"


def write_mamba_model_dir(models_dir: Path) -> Path:
    """An M1-shaped registry entry: context_mil/mamba on phikon_v2 with an experimental card.

    Synthetic summaries only; nothing here is a result of any model. The checkpoint carries the
    refit ``epochs_source`` variant ``M1`` (as the real M1 card does) and the card an experimental
    deployment block with the single allow-listed inference override.
    """
    import json

    from wsi_ai.features.encoder_specs import ENCODER_SPECS
    from wsi_ai.models import model_card as model_card_module
    from wsi_ai.models.checkpoint import PROVENANCE_TRAINED, CheckpointContract
    from wsi_ai.models.model_card import (
        DEPLOYMENT_EXPERIMENTAL,
        HELD_OUT_NOT_EVALUATED,
        HELD_OUT_NOT_EVALUATED_STATUS,
        SCOPE_STATEMENT_EN,
    )

    spec = ENCODER_SPECS["phikon_v2"]
    fingerprint = spec.preprocessing.fingerprint()
    task = {"task_id": "tcga_nsclc_luad_lusc", "task_name": "NSCLC histological subtype: LUAD vs LUSC",
            "label_mapping": {"LUAD": 0, "LUSC": 1}, "num_classes": 2, "prediction_unit": "slide"}
    contract = CheckpointContract(
        model_id=M1_TEST_MODEL_ID, model_version="1.0.0", architecture="context_mil",
        model_config={"in_dim": 1024, "num_classes": 2, "hidden_dim": 16, "attention_dim": 8, "dropout": 0.0,
                      "mixer": "mamba",
                      "mixer_config": {"direction": "bi", "positional_encoding": False, "scan_backend": "kernel"},
                      "max_full_bag": 4096},
        task=task, embedding_dim=1024,
        encoder={"encoder_id": "phikon_v2", "encoder_version": "1.0.0", "encoder_weights_sha256": "0" * 64,
                 "preprocessing_fingerprint": fingerprint},
        encoders=[{"role": "primary", "encoder_id": "phikon_v2", "encoder_version": "1.0.0",
                   "encoder_weights_sha256": "0" * 64, "preprocessing_fingerprint": fingerprint,
                   "embedding_dim": 1024, "license": spec.license}],
        patch_extraction={"resolution_mode": "native_level", "output_width": 256, "output_height": 256,
                          "target_mpp_x": None, "target_mpp_y": None, "native_level": 0},
        feature_algorithm={"name": "frozen_encoder_patch_features", "version": "1.0.0"},
        training={"refit": {"rule": "fixed_epochs", "weights": "final", "epochs": 2,
                            "epochs_source": {"schema": "phase19-refit-source/1", "variant": "M1"}}},
        software={"python": "3.12.0"}, provenance=PROVENANCE_TRAINED,
        format_version="1.2", requires_coords=True, coord_unit="grid", ordering="hilbert",
        supports_exact_contribution=True, permutation_invariant=True,
        calibration={"method": "temperature", "temperature": 1.3, "fitted_on": "pooled_oof_logits"},
        weights_sha256="a" * 64,
    )
    assert contract.validate() == []
    directory = models_dir / M1_TEST_MODEL_ID
    directory.mkdir(parents=True)
    (directory / "checkpoint.json").write_text(json.dumps(contract.to_dict()))
    encoders = model_card_module._encoders_block(contract, v11=True)
    card: dict = {
        "schema": "model-card/1.1",
        "model": {
            "model_id": contract.model_id, "model_version": contract.model_version,
            "created_at": "2026-12-13T00:00:00Z", "weights_sha256": contract.weights_sha256,
            "weights_sha256_prefix": contract.weights_sha256[:12], "contract_sha256": "b" * 64,
            "variant": None, "architecture": contract.architecture,
            "architecture_description": model_card_module.describe_architecture(contract), "fusion": None,
        },
        "encoders": encoders,
        "task": {
            "task_id": task["task_id"], "task_name": task["task_name"], "class_names": contract.class_names,
            "class_display_names": None, "vi_status": "UNVERIFIED",
            "scope_statement": {"en": SCOPE_STATEMENT_EN, "vi": None},
        },
        "training_data": {"dataset": "synthetic"},
        "protocol": {
            "cv": {"note": "synthetic"},
            "refit": {"rule": "fixed_epochs", "weights": "final", "epochs": 2,
                      "epochs_source": {"schema": "phase19-refit-source/1", "variant": "M1"}},
        },
        "cv_estimate": {"metric": "roc_auc", "mean": 0.84, "ci95": [0.76, 0.91],
                        "label": "model-selection estimate"},
        "metrics": {},
        "held_out_test": {"status": HELD_OUT_NOT_EVALUATED_STATUS, "text": HELD_OUT_NOT_EVALUATED,
                           "test_access_count": 0},
        "calibration": {"method": "temperature", "temperature": 1.3, "at_bound": False},
        "confidence_bands": None,
        "bias_checks": {},
        "shortcut_review": None,
        "honesty_level": "TRAINED-ON-REAL",
        "honesty_note": "synthetic test assembly",
        "limitations": ["Synthetic test assembly; carries no diagnostic meaning."],
        "provenance": {"run_honesty_levels": {"cv": "TRAINED-ON-REAL", "refit": "TRAINED-ON-REAL"}},
        "ablation": None,
        "deployment": {"status": DEPLOYMENT_EXPERIMENTAL, "eval_protocol_sha256": "f" * 64},
        "inference_overrides": {"mixer_config.scan_backend": "reference"},
    }
    notice = model_card_module._required_license_notice(encoders, None)
    if notice is not None:
        card["license_notice"] = notice
    assert model_card_module.validate_model_card(card, contract=contract) == []
    (directory / "model_card.json").write_text(json.dumps(card))
    return directory


def test_models_list_exposes_display_labels(client, settings):
    write_trained_model_dir(settings.models_dir)
    write_dual_trained_model_dir(settings.models_dir, model_id="tcga_v4_dual_test",
                                 created_at="2026-10-01T00:00:00Z")
    write_mamba_model_dir(settings.models_dir)
    entries = {entry["model_id"]: entry for entry in client.get("/api/models").json()}

    v0 = entries[TRAINED_MODEL_ID]
    assert v0["variant_id"] == "V0" and v0["mixer"] is None and v0["role"] == "baseline"
    assert v0["display_label"] == "V0 · ResNet-50 (baseline)"

    v4 = entries["tcga_v4_dual_test"]
    assert v4["variant_id"] == "V4" and v4["mixer"] is None and v4["role"] == "deployed"
    assert v4["display_label"] == "V4 · ConvNeXt V2-Tiny + Swin-T (deployed)"

    m1 = entries[M1_TEST_MODEL_ID]
    assert m1["variant_id"] == "M1" and m1["mixer"] == "mamba" and m1["role"] == "experimental"
    assert m1["display_label"] == "M1 · Phikon-v2 + Mamba (experimental)"

    write_trained_model_dir(settings.models_dir, model_id="tcga_plain_abmil", with_card=False)
    plain = {entry["model_id"]: entry for entry in client.get("/api/models").json()}["tcga_plain_abmil"]
    assert plain["display_label"] == "tcga_plain_abmil · ResNet-50"
    assert plain["variant_id"] is None and plain["mixer"] is None and plain["role"] is None

    bad = settings.models_dir / "tcga_broken"
    bad.mkdir(parents=True)
    (bad / "checkpoint.json").write_text("{}")
    broken = {entry["model_id"]: entry for entry in client.get("/api/models").json()}["tcga_broken"]
    assert broken["status"] == "invalid"
    assert broken["display_label"] is None and broken["variant_id"] is None
    assert broken["mixer"] is None and broken["role"] is None


# --------------------------------------------------------------------------- Phase 16: evaluated held-out block (D-35)
def _held_out_entry(value, lo, hi, method="stratified bootstrap", reason=None) -> dict:
    return {"value": value, "ci95": [lo, hi], "ci_method": method, "reason": reason}


def _before_after(before, after) -> dict:
    return {"before_t": _held_out_entry(*before), "after_t": _held_out_entry(*after)}


def evaluated_block(weights_sha256_prefix: str, *, n_patients: int = 30, n_institutions: int = 5, access: int = 1,
                    **overrides) -> dict:
    """A D-33 evaluated block in the shape ``heldout.held_out_card_block`` builds it (SYNTHETIC placeholder numbers:
    plumbing only, not the result of any model). Hashes are 12-hex prefixes and the label comes from the wording
    module, so ``apply_held_out_results`` plus ``validate_model_card`` accept it for a card with that weights prefix."""
    from wsi_ai.evaluation import wording

    label = wording.held_out_label(n_patients, n_institutions, access)
    block = {
        "status": "evaluated",
        "label": label,
        "text": f"{label}: ROC-AUC 0.84 (95 % CI 0.62-0.96)",
        "test_access_count": access,
        "rerun_count": 0,
        "evaluated_at": "2026-11-01T12:00:00Z",
        "test_run_id": "20261101-1200_heldout_0123abcd",
        "subject_sha256_prefix": "0123456789ab",
        "lock_file_sha256_after_prefix": "fedcba987654",
        "member_id": "V0",
        "member_weights_sha256_prefix": weights_sha256_prefix,
        "n_patients": n_patients,
        "n_slides": 30,
        "n_institutions": n_institutions,
        "class_counts": {"LUAD": 15, "LUSC": 15},
        "metrics": {
            "roc_auc": _held_out_entry(0.84, 0.62, 0.96),
            "balanced_accuracy": _held_out_entry(0.77, 0.58, 0.9),
            "accuracy": {**_held_out_entry(0.77, 0.59, 0.88, "Wilson score interval"), "wilson95": [0.59, 0.88]},
            "macro_f1": _held_out_entry(0.76, 0.55, 0.89),
            "pr_auc": {"LUAD": _held_out_entry(0.83, 0.6, 0.95), "LUSC": _held_out_entry(0.82, 0.58, 0.95)},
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


def rewrite_card_evaluated(directory: Path, **block_overrides) -> dict:
    """Replace ``directory/model_card.json`` in place (write a sibling, ``os.replace`` over the card, as
    ``update_model_card.py`` does) with the card plus an evaluated 1.2 block. Returns the block."""
    import json

    from wsi_ai.models.model_card import apply_held_out_results

    path = directory / "model_card.json"
    card = json.loads(path.read_text())
    block = evaluated_block(card["model"]["weights_sha256_prefix"], **block_overrides)
    temporary = directory / ".model_card.json.tmp"
    temporary.write_text(json.dumps(apply_held_out_results(card, block)))
    os.replace(temporary, path)
    return block


def test_models_list_exposes_held_out_metrics_when_evaluated(client, settings):
    """Tracer (EVV-03, D-35): an evaluated 1.2 card gives the AnalysisPanel its held-out fields through GET /api/models."""
    import json
    import re

    from wsi_ai.privacy import scan_public_payload

    directory = write_trained_model_dir(settings.models_dir)
    (before,) = client.get("/api/models").json()
    assert before["held_out_test_status"] == "not_yet_evaluated"
    assert before["held_out_roc_auc"] is None and before["held_out_rerun_count"] is None

    block = rewrite_card_evaluated(directory)
    response = client.get("/api/models")
    assert response.status_code == 200
    (entry,) = response.json()
    assert entry["status"] == "available"
    assert entry["held_out_test_status"] == "evaluated"
    assert entry["held_out_roc_auc"] == {
        "value": 0.84, "ci95": [0.62, 0.96], "n_patients": 30, "n_institutions": 5, "label": block["label"],
    }
    assert entry["held_out_test_access_count"] == 1
    assert entry["held_out_rerun_count"] == 0
    body = json.dumps(response.json())
    assert scan_public_payload(response.json(), forbid_internal_ids=True, url_fields=()) == []
    assert re.search(r"[0-9a-fA-F]{64}", body) is None
    assert "test_run_id" not in body and "member_weights" not in body  # named projection, never the raw block


def test_held_out_roc_auc_is_a_typed_model(client, settings):
    """16-31 IN-06b: ``held_out_roc_auc`` is a closed five-key model; the GET /api/models JSON keeps its shape (D-35)."""
    from app.schemas.analysis import HeldOutRocAuc, ModelInfo
    from pydantic import ValidationError

    assert ModelInfo.model_fields["held_out_roc_auc"].annotation == (HeldOutRocAuc | None)
    assert set(HeldOutRocAuc.model_fields) == {"value", "ci95", "n_patients", "n_institutions", "label"}
    with pytest.raises(ValidationError):
        HeldOutRocAuc.model_validate({"value": 0.8, "ci95": [0.6, 0.9], "n_patients": 30, "n_institutions": 5,
                                      "label": "x", "extra": 1})
    assert HeldOutRocAuc().model_dump() == {
        "value": None, "ci95": None, "n_patients": None, "n_institutions": None, "label": None,
    }

    directory = write_trained_model_dir(settings.models_dir)
    (before,) = client.get("/api/models").json()
    assert before["held_out_roc_auc"] is None
    block = rewrite_card_evaluated(directory)
    (entry,) = client.get("/api/models").json()
    assert entry["held_out_roc_auc"] == {
        "value": 0.84, "ci95": [0.62, 0.96], "n_patients": 30, "n_institutions": 5, "label": block["label"],
    }
    assert list(entry["held_out_roc_auc"]) == ["value", "ci95", "n_patients", "n_institutions", "label"]


@pytest.mark.parametrize("metrics, expected_value, expected_ci", [
    ({"roc_auc": {"value": None, "ci95": None, "reason": "single class"}}, None, None),
    ({"roc_auc": {"value": 0.8, "ci95": [0.6]}}, 0.8, None),
    ({"roc_auc": {"value": float("nan"), "ci95": [0.1, float("inf")]}}, None, None),
    ({"roc_auc": {"value": True, "ci95": ["a", "b"]}}, None, None),
    ({"roc_auc": "0.9"}, None, None),
    ("not a dict", None, None),
])
def test_held_out_fields_never_invent_numbers(metrics, expected_value, expected_ci):
    """A malformed or undefined ROC-AUC entry projects to nulls (the panel shows n/a), never to a guess or a raise."""
    from app.services.analysis_service import _card_public_fields

    fields = _card_public_fields({"held_out_test": {"status": "evaluated", "metrics": metrics, "test_access_count": 2}})
    assert fields["held_out_roc_auc"]["value"] == expected_value
    assert fields["held_out_roc_auc"]["ci95"] == expected_ci
    assert fields["held_out_test_access_count"] == 2 and fields["held_out_rerun_count"] is None
    unevaluated = _card_public_fields({"held_out_test": {"status": "not_yet_evaluated", "test_access_count": 0}})
    assert unevaluated["held_out_roc_auc"] is None and unevaluated["held_out_test_access_count"] == 0


def result_payload(slide_id: str, inference_id: str, **overrides) -> dict:
    """A completed 1.0.0-shaped result.json body (SYNTHETIC numbers; plumbing only). ``overrides`` add or replace keys."""
    payload = {
        "inference_id": inference_id,
        "status": "completed", "slide_id": slide_id, "slide_version": "v", "extraction_id": "ext_" + "0" * 16,
        "task_id": "tcga_nsclc_luad_lusc", "task_name": "NSCLC", "model_id": TRAINED_MODEL_ID,
        "model_version": "1.0.0", "model_architecture": "abmil", "model_provenance": "trained_on_labeled_data",
        "encoder_id": "resnet50_trunc_imagenet", "encoder_version": "1.0.0", "feature_cache_id": "feat_" + "0" * 16,
        "feature_cache_hit": True, "class_names": ["LUAD", "LUSC"], "predicted_class": "LUAD", "predicted_index": 0,
        "class_probabilities": {"LUAD": 0.9, "LUSC": 0.1}, "patch_count": 16, "attention_available": True,
        "device": {"device": "cpu"}, "runtime": {}, "pipeline_version": "1.0.0", "disclaimer": "x",
        "created_at": "2026-10-15T00:00:00Z",
    }
    payload.update(overrides)
    return payload


def seed_result(settings, slide_id: str, inference_id: str, **overrides) -> dict:
    """Write ``result_payload`` under the processed dir the way the pipeline would and return it."""
    import json

    payload = result_payload(slide_id, inference_id, **overrides)
    directory = settings.processed_dir / slide_id / "inference" / inference_id
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "result.json").write_text(json.dumps(payload))
    return payload


def test_inference_result_passes_calibration_fields_without_calibrated_key(client, settings, slide_id):
    import json

    inf_id = "inf_" + "1" * 16
    legacy_id = "inf_" + "2" * 16
    base = {
        "status": "completed", "slide_id": slide_id, "slide_version": "v", "extraction_id": "ext_" + "0" * 16,
        "task_id": "tcga_nsclc_luad_lusc", "task_name": "NSCLC", "model_id": TRAINED_MODEL_ID,
        "model_version": "1.0.0", "model_architecture": "abmil", "model_provenance": "trained_on_labeled_data",
        "encoder_id": "resnet50_trunc_imagenet", "encoder_version": "1.0.0", "feature_cache_id": "feat_" + "0" * 16,
        "feature_cache_hit": True, "class_names": ["LUAD", "LUSC"], "predicted_class": "LUAD", "predicted_index": 0,
        "class_probabilities": {"LUAD": 0.9, "LUSC": 0.1}, "patch_count": 16, "attention_available": True,
        "device": {"device": "cpu"}, "runtime": {}, "pipeline_version": "1.0.0", "disclaimer": "x",
        "created_at": "2026-10-15T00:00:00Z",
    }
    calibration = {"method": "temperature", "temperature": 1.3, "source": "checkpoint_contract"}
    probs = {"LUAD": 0.8, "LUSC": 0.2}
    for iid, extra in ((inf_id, {"calibration": calibration, "calibrated_class_probabilities": probs}),
                       (legacy_id, {})):
        d = settings.processed_dir / slide_id / "inference" / iid
        d.mkdir(parents=True)
        (d / "result.json").write_text(json.dumps({**base, "inference_id": iid, **extra}))

    result = client.get(f"/api/inference/{inf_id}").json()["result"]
    assert result["calibration"] == calibration
    assert result["calibrated_class_probabilities"] == probs
    assert result["class_probabilities"] == {"LUAD": 0.9, "LUSC": 0.1}
    assert "calibrated" not in _json_keys(result)

    legacy = client.get(f"/api/inference/{legacy_id}").json()["result"]
    assert legacy["calibration"] is None and legacy["calibrated_class_probabilities"] is None

    status = client.get(f"/api/slides/{slide_id}/analysis-status").json()
    assert {r["inference_id"] for r in status["inference_results"]} == {inf_id, legacy_id}
    assert "calibrated" not in _json_keys(status)


def test_inference_result_carries_d37_display_strings(client, settings, slide_id):
    import json

    base = {
        "status": "completed", "slide_id": slide_id, "slide_version": "v", "extraction_id": "ext_" + "0" * 16,
        "task_id": "tcga_nsclc_luad_lusc", "task_name": "NSCLC", "model_id": TRAINED_MODEL_ID,
        "model_version": "1.0.0", "model_architecture": "abmil", "model_provenance": "trained_on_labeled_data",
        "encoder_id": "resnet50_trunc_imagenet", "encoder_version": "1.0.0", "feature_cache_id": "feat_" + "0" * 16,
        "feature_cache_hit": True, "class_names": ["LUAD", "LUSC"], "predicted_class": "LUAD", "predicted_index": 0,
        "patch_count": 16, "attention_available": True,
        "device": {"device": "cpu"}, "runtime": {}, "pipeline_version": "1.0.0", "disclaimer": "x",
        "created_at": "2026-10-15T00:00:00Z",
    }
    calibration = {"method": "temperature", "temperature": 1.3, "source": "checkpoint_contract"}
    cases = {
        "inf_" + "3" * 16: {
            "class_probabilities": {"LUAD": 0.8205, "LUSC": 0.1795}, "calibration": calibration,
            "calibrated_class_probabilities": {"LUAD": 0.0075, "LUSC": 0.9925},
        },
        "inf_" + "4" * 16: {"class_probabilities": {"LUAD": 0.8205, "LUSC": 0.1795}},  # legacy: no calibration
        "inf_" + "5" * 16: {"class_probabilities": {"LUAD": 1.5, "LUSC": 0.1795}},  # out of range -> null map
    }
    for iid, extra in cases.items():
        d = settings.processed_dir / slide_id / "inference" / iid
        d.mkdir(parents=True)
        (d / "result.json").write_text(json.dumps({**base, "inference_id": iid, **extra}))

    shown = client.get("/api/inference/inf_" + "3" * 16).json()["result"]
    assert shown["class_probabilities_display"] == {"LUAD": "82.1%", "LUSC": "17.9%"}
    assert shown["calibrated_class_probabilities_display"] == {"LUAD": "0.7%", "LUSC": "99.3%"}
    assert "calibrated" not in _json_keys(shown)
    # the numbers stay the contract
    assert shown["class_probabilities"] == {"LUAD": 0.8205, "LUSC": 0.1795}

    legacy = client.get("/api/inference/inf_" + "4" * 16).json()["result"]
    assert legacy["class_probabilities_display"] == {"LUAD": "82.1%", "LUSC": "17.9%"}
    assert legacy["calibrated_class_probabilities_display"] is None

    bad = client.get("/api/inference/inf_" + "5" * 16).json()["result"]
    assert bad["class_probabilities_display"] is None

    # the same strings reach the aggregate status the panel reads
    status = client.get(f"/api/slides/{slide_id}/analysis-status").json()
    by_id = {r["inference_id"]: r for r in status["inference_results"]}
    assert by_id["inf_" + "3" * 16]["calibrated_class_probabilities_display"] == {"LUAD": "0.7%", "LUSC": "99.3%"}
    assert by_id["inf_" + "5" * 16]["class_probabilities_display"] is None
    assert "calibrated" not in _json_keys(status)


@pytest.mark.parametrize("probs", [
    None, [0.5, 0.5], "LUAD", {"LUAD": None, "LUSC": 0.5}, {"LUAD": float("nan"), "LUSC": 0.5},
    {"LUAD": float("inf"), "LUSC": 0.5}, {"LUAD": -0.1, "LUSC": 1.1}, {"LUAD": True, "LUSC": 0.5},
    {"LUAD": "0.5", "LUSC": 0.5},
])
def test_display_percents_is_null_for_a_map_with_a_bad_value(probs):
    from app.services.analysis_service import _display_percents

    assert _display_percents(probs) is None


def test_display_percents_uses_the_d37_rule():
    from app.services.analysis_service import _display_percents

    assert _display_percents({"LUAD": 0.9925, "LUSC": 0.0075}) == {"LUAD": "99.3%", "LUSC": "0.7%"}


def test_models_card_read_is_cached_by_mtime(client, settings, monkeypatch):
    import os

    import app.services.analysis_service as service_module

    directory = write_trained_model_dir(settings.models_dir)
    calls = []
    real = service_module.load_model_card

    def spy(model_dir):
        calls.append(model_dir)
        return real(model_dir)

    monkeypatch.setattr(service_module, "load_model_card", spy)
    first = client.get("/api/models").json()
    second = client.get("/api/models").json()
    assert first == second and first[0]["honesty_level"] == "TRAINED-ON-REAL"
    assert len(calls) == 1, "the second poll must be served from the cache"

    card_path = directory / "model_card.json"
    stat = card_path.stat()
    os.utime(card_path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 5_000_000_000))
    assert client.get("/api/models").json() == first
    assert len(calls) == 2, "touching model_card.json must trigger a re-read"

    ckpt = directory / "checkpoint.json"
    stat = ckpt.stat()
    os.utime(ckpt, ns=(stat.st_atime_ns, stat.st_mtime_ns + 5_000_000_000))
    client.get("/api/models")
    assert len(calls) == 3, "touching checkpoint.json must trigger a re-read"


# --------------------------------------------------------------------------- end to end
@requires_weights
class TestEndToEnd:
    def test_feature_job_dedup_status_and_cache_hit(self, tmp_path, data_dir, wsi_path):
        settings = ai_settings(tmp_path, data_dir)
        with make_client(settings) as c:
            sid = c.get("/api/slides").json()[0]["slide_id"]
            ext = save_extraction(c, sid)
            r1 = c.post(f"/api/slides/{sid}/features/extract", json={"extraction_id": ext})
            assert r1.status_code == 202 and r1.json()["status"] == "queued"
            r2 = c.post(f"/api/slides/{sid}/features/extract", json={"extraction_id": ext})
            assert r2.json()["job"]["job_id"] == r1.json()["job"]["job_id"]  # no duplicate job
            fid = r1.json()["feature_id"]
            st = c.get(f"/api/slides/{sid}/features/{fid}").json()
            assert st["status"] == "queued" and "slide_path" not in str(st)

            # Start the dispatcher: the real worker process extracts features.
            c.app.state.job_service.start()
            job = wait_job(c, r1.json()["job"]["job_id"])
            assert job["status"] == "completed", job
            assert job["progress_done"] == job["progress_total"] == 16
            done = c.get(f"/api/slides/{sid}/features/{fid}").json()
            assert done["status"] == "completed" and done["cache"]["embedding_dim"] == 1024
            assert done["cache"]["runtime"]["device"]["device"] == "cpu"

            again = c.post(f"/api/slides/{sid}/features/extract", json={"extraction_id": ext})
            assert again.status_code == 200 and again.json()["status"] == "completed"
            assert [f["feature_id"] for f in c.get(f"/api/slides/{sid}/features").json()] == [fid]

    def test_viewer_keeps_serving_tiles_during_ai_job(self, tmp_path, data_dir, wsi_path):
        settings = ai_settings(tmp_path, data_dir, ai_worker_enabled=True)
        with make_client(settings) as c:
            sid = c.get("/api/slides").json()[0]["slide_id"]
            ext = save_extraction(c, sid, roi=None)  # 256 patches -> a longer job
            job_id = c.post(f"/api/slides/{sid}/features/extract", json={"extraction_id": ext}).json()["job"]["job_id"]
            deadline = time.time() + 60
            while c.get(f"/api/jobs/{job_id}").json()["status"] != "running" and time.time() < deadline:
                time.sleep(0.1)
            latencies = []
            for col in range(4):
                t0 = time.perf_counter()
                tile = c.get(f"/api/slides/{sid}/slide_files/12/{col}_0.jpeg")
                latencies.append(time.perf_counter() - t0)
                assert tile.status_code == 200
            assert c.get(f"/api/jobs/{job_id}").json()["status"] in ("running", "completed")
            assert max(latencies) < 2.0, latencies
            assert wait_job(c, job_id, timeout=600)["status"] == "completed"

    def test_prediction_pipeline_with_synthetic_checkpoint(self, tmp_path, data_dir, wsi_path):
        settings = ai_settings(tmp_path, data_dir, allow_synthetic_models=True, ai_worker_enabled=True)
        with make_client(settings) as c:
            sid = c.get("/api/slides").json()[0]["slide_id"]
            ext = save_extraction(c, sid)
            write_synthetic_checkpoint(settings.models_dir, c, sid, ext)
            models = c.get("/api/models").json()
            assert models[0]["model_id"] == "synthetic_abmil"
            assert models[0]["provenance"] == "synthetic_test_fixture"

            r = c.post(f"/api/slides/{sid}/predict", json={"extraction_id": ext, "model_id": "synthetic_abmil"})
            assert r.status_code == 202, r.text
            inf_id = r.json()["inference_id"]
            job = wait_job(c, r.json()["job"]["job_id"])
            assert job["status"] == "completed", job
            res = c.get(f"/api/inference/{inf_id}").json()
            assert res["status"] == "completed"
            result = res["result"]
            assert result["model_provenance"] == "synthetic_test_fixture"
            assert abs(sum(result["class_probabilities"].values()) - 1.0) < 1e-5
            assert result["patch_count"] == 16 and result["feature_cache_id"] == res["feature_id"]

            again = c.post(f"/api/slides/{sid}/predict", json={"extraction_id": ext, "model_id": "synthetic_abmil"})
            assert again.status_code == 200 and again.json()["result"]["inference_id"] == inf_id
            status = c.get(f"/api/slides/{sid}/analysis-status").json()
            assert status["inference_results"][0]["inference_id"] == inf_id

    def test_incompatible_model_rejected_before_job(self, tmp_path, data_dir, wsi_path):
        settings = ai_settings(tmp_path, data_dir, allow_synthetic_models=True)
        with make_client(settings) as c:
            sid = c.get("/api/slides").json()[0]["slide_id"]
            ext = save_extraction(c, sid)
            write_synthetic_checkpoint(settings.models_dir, c, sid, ext, model_id="m224", output_size=224)
            r = c.post(f"/api/slides/{sid}/predict", json={"extraction_id": ext, "model_id": "m224"})
            assert r.status_code == 422 and r.json()["error"]["code"] == "incompatible_model"
            assert c.get(f"/api/slides/{sid}/analysis-status").json()["active_jobs"] == []


# --------------------------------------------------------------------------- feature_ids on GET (09-08, D-23)
def test_get_inference_fills_feature_ids(client, settings, slide_id):
    two = ["feat_" + "a" * 16, "feat_" + "b" * 16]
    new_id, old_id = "inf_" + "6" * 16, "inf_" + "7" * 16
    seed_result(settings, slide_id, new_id, feature_cache_id=two[0], feature_cache_ids=two,
                encoder_ids=["enc_a", "enc_b"], feature_cache_hits=[True, False], pipeline_version="1.0.0")
    seed_result(settings, slide_id, old_id, feature_cache_id="feat_" + "c" * 16)  # a stored 1.0.0 result

    new = client.get(f"/api/inference/{new_id}").json()
    assert new["status"] == "completed" and new["feature_ids"] == two and new["feature_id"] == two[0]
    old = client.get(f"/api/inference/{old_id}").json()
    assert old["status"] == "completed" and old["feature_ids"] == ["feat_" + "c" * 16]
    assert old["feature_id"] == "feat_" + "c" * 16


def test_status_carries_feature_ids_for_pending_dual_path_job(client, slide_id):
    from wsi_ai.workers.analysis_worker import JOB_INFERENCE

    two = ["feat_" + "a" * 16, "feat_" + "b" * 16]
    inference_id = "inf_" + "8" * 16
    spec = {"model_id": "two_part", "feature_id": two[0], "feature_ids": two}
    legacy_id = "inf_" + "9" * 16
    legacy_spec = {"model_id": "one_part", "feature_id": two[1]}  # a job queued before 09-08 has no list
    jobs = client.app.state.job_service
    jobs.submit(JOB_INFERENCE, slide_id, inference_id, spec)
    jobs.submit(JOB_INFERENCE, slide_id, legacy_id, legacy_spec)

    pending = client.get(f"/api/inference/{inference_id}").json()
    assert pending["status"] == "queued" and pending["result"] is None
    assert pending["feature_ids"] == two and pending["feature_id"] == two[0]
    legacy = client.get(f"/api/inference/{legacy_id}").json()
    assert legacy["feature_ids"] == [two[1]] and legacy["feature_id"] == two[1]


# --------------------------------------------------------------------------- dual-path cards, deployed flag (09-08, D-23)
CNN_ENCODER, TRANSFORMER_ENCODER = "convnextv2_tiny_in22k_imagenet", "swin_tiny_in22k_imagenet"
_ABLATION_RUN = "20260920T000000Z_ablation_01234567"
_ABLATION = {
    "run_id": _ABLATION_RUN, "estimate_label": "model-selection estimate",
    "hypotheses": [{"id": "H1", "comparison": "V4 vs V0", "mean_delta": 0.012, "ci95": [-0.04, 0.06], "p_holm": 0.41,
                    "conclusion_code": "inconclusive",
                    "wording": "The difference between V4 and V0 is within what this sample size cannot resolve."}],
    "detectable_delta_note": "With 150 slides only large AUROC differences are detectable.",
}


def write_dual_trained_model_dir(models_dir: Path, *, model_id: str, created_at: str, variant: str = "V4",
                                 deployment_status: str | None = "deployed", swap_roles: bool = False) -> Path:
    """A trained-provenance dual-path registry entry (checkpoint.json + model_card.json, no weights file).

    Synthetic summaries only; the registry and the card reader parse JSON, so no PyTorch is needed to read it.
    ``deployment_status=None`` writes a card without a deployment block; ``swap_roles`` breaks the D-13 role order.
    """
    import json

    from wsi_ai.datasets import tcga_nsclc  # noqa: F401 - the card task id source
    from wsi_ai.features.encoder_specs import ENCODER_SPECS
    from wsi_ai.models.checkpoint import PROVENANCE_TRAINED, CheckpointContract
    from wsi_ai.models.dual_path import DualPathABMILConfig
    from wsi_ai.models.model_card import DEPLOYED_SELECTED_BY, build_model_card

    def part(role: str, encoder_id: str) -> dict:
        spec = ENCODER_SPECS[encoder_id]
        return {"role": role, "encoder_id": encoder_id, "encoder_version": spec.encoder_version,
                "encoder_weights_sha256": "c" * 64, "preprocessing_fingerprint": spec.preprocessing.fingerprint(),
                "embedding_dim": spec.embedding_dim, "license": spec.license}

    roles = ("transformer", "cnn") if swap_roles else ("cnn", "transformer")
    config = DualPathABMILConfig(in_dim=1536, num_classes=2, branch_roles=("cnn", "transformer"),
                                 branch_dims=(768, 768), fusion="concat_channel_attention")
    contract = CheckpointContract(
        model_id=model_id, model_version="1.0.0", architecture="dual_path_abmil", model_config=config.to_dict(),
        task={"task_id": "tcga_nsclc_luad_lusc", "task_name": "NSCLC histological subtype: LUAD vs LUSC",
              "label_mapping": {"LUAD": 0, "LUSC": 1}, "num_classes": 2, "prediction_unit": "slide"},
        embedding_dim=1536, format_version="1.1",
        encoders=[part(roles[0], CNN_ENCODER), part(roles[1], TRANSFORMER_ENCODER)],
        encoder={k: part("cnn", CNN_ENCODER)[k] for k in
                 ("encoder_id", "encoder_version", "encoder_weights_sha256", "preprocessing_fingerprint")},
        patch_extraction={"resolution_mode": "native_level", "output_width": 256, "output_height": 256,
                          "target_mpp_x": None, "target_mpp_y": None, "native_level": 0},
        feature_algorithm={"name": "frozen_encoder_patch_features", "version": "1.0.0"},
        training={"cv": dict(_CARD_CV),
                  "refit": {"train_n": 800, "inner_val_n": 100, "best_epoch": 17, "stopped_early": False, "seed": 7,
                            "weights": "final_epoch", "epochs": 39},
                  "ablation": {"variant": variant, "run_id": _ABLATION_RUN}},
        software={"python": "3.12.0"}, provenance=PROVENANCE_TRAINED, weights_sha256=CARD_WEIGHTS_SHA,
        calibration=dict(_CARD_CALIBRATION), created_at=created_at,
    )
    directory = models_dir / model_id
    directory.mkdir(parents=True)
    (directory / "checkpoint.json").write_text(json.dumps(contract.to_dict()))
    if swap_roles:
        return directory  # an invalid contract: no card
    deployment = None if deployment_status is None else {
        "status": deployment_status, "variant_id": variant, "eval_protocol_sha256": "f" * 64,
        **({"selected_by": DEPLOYED_SELECTED_BY} if deployment_status == "deployed" else {}),
    }
    card = build_model_card(
        contract,
        cv_summary={"label": "model-selection estimate", "n_patients": 900, "n_slides": 1000,
                    "metrics": {"roc_auc": {"mean": 0.9, "sd": 0.02, "ci95": [0.88, 0.92], "ci_method": "t", "n": 15}},
                    "pooled_oof": {"roc_auc": 0.89}},
        calibration={"temperature": 1.3, "at_bound": False, "per_repeat_t": [1.3, 1.3, 1.3],
                     "before": {"brier": 0.12, "ece_em5": 0.06, "nll": 0.4},
                     "after_crossfit": {"brier": 0.1, "ece_em5": 0.03, "nll": 0.3, "n_fits": 45, "n_fits_at_bound": 0},
                     "transfer_note": "T is fitted on cross-validation logits and applied to the refit model."},
        bias={"site_probe": {"auc": 0.7}, "scanner_probe": {"auc": 0.6}, "confounder_baselines": {}, "flags": []},
        cv_manifest={"run_id": _CARD_CV["cv_run_id"], "git": {"commit": "1234567", "dirty": False},
                     "test_access_count": 0, "honesty_level": "TRAINED-ON-REAL"},
        refit_manifest={"run_id": "20260905T000000Z_refit-v4_89abcdef", "git": {"commit": "1234567", "dirty": False},
                        "software": {"python": "3.12.0"},
                        "config": {"path": "experiments/configs/refit.yaml", "sha256": "9" * 64},
                        "variant": variant, "test_access_count": 0, "honesty_level": "TRAINED-ON-REAL"},
        task=_card_task(), contract_sha256="b" * 64,
        ablation=dict(_ABLATION), deployment=deployment,
    )
    (directory / "model_card.json").write_text(json.dumps(card))
    return directory


V11_RESULT_KEYS = {
    "encoder_ids": ["enc_a", "enc_b"], "feature_cache_ids": ["feat_" + "a" * 16, "feat_" + "b" * 16],
    "feature_cache_hits": [True, False], "bag_feature_key": "feat_" + "a" * 16 + "+feat_" + "b" * 16,
    "model_fusion": "concat_channel_attention", "class_logits": {"LUAD": 0.4, "LUSC": -0.4},
    "has_class_contribution": True, "class_contribution_residual_max": 1e-7, "attention_schema_version": "1.1",
}


def test_inference_result_schema_accepts_v1_0_and_v1_1(client, settings, slide_id):
    from app.schemas.analysis import InferenceResult
    from app.services.analysis_service import _result_fields

    old = InferenceResult(**result_payload(slide_id, "inf_" + "a" * 16))
    assert old.encoder_ids == [] and old.feature_cache_ids == [] and old.feature_cache_hits == []
    assert old.bag_feature_key is None and old.model_fusion is None and old.class_logits is None
    assert old.has_class_contribution is False and old.class_contribution_residual_max is None
    assert old.attention_schema_version is None

    new_payload = result_payload(slide_id, "inf_" + "b" * 16, pipeline_version="1.1.0", **V11_RESULT_KEYS)
    new = InferenceResult(**new_payload)
    for key, value in V11_RESULT_KEYS.items():
        assert getattr(new, key) == value, key
    assert "calibrated" not in InferenceResult.model_fields  # R-30: no calibrated-ness field is added

    # unknown keys are still dropped, known 1.1 keys are kept
    fields = _result_fields({**new_payload, "bogus_key": 1, "slide_path": "/x/y"})
    assert "bogus_key" not in fields and "slide_path" not in fields and fields["encoder_ids"] == ["enc_a", "enc_b"]

    # and both shapes are served by the API with the list fields filled for 1.1 only
    seed_result(settings, slide_id, "inf_" + "a" * 16)
    seed_result(settings, slide_id, "inf_" + "b" * 16, pipeline_version="1.1.0", **V11_RESULT_KEYS)
    got_old = client.get("/api/inference/inf_" + "a" * 16).json()["result"]
    got_new = client.get("/api/inference/inf_" + "b" * 16).json()["result"]
    assert got_old["feature_cache_ids"] == [] and got_old["has_class_contribution"] is False
    assert got_new["feature_cache_ids"] == V11_RESULT_KEYS["feature_cache_ids"]
    assert got_new["class_logits"] == V11_RESULT_KEYS["class_logits"] and got_new["model_fusion"] == "concat_channel_attention"
    assert "calibrated" not in _json_keys(got_new)


def test_models_expose_fusion_variant_and_deployed(client, settings):
    write_trained_model_dir(settings.models_dir)  # the V0 abmil, no deployment block
    write_dual_trained_model_dir(settings.models_dir, model_id="tcga_v4_new", created_at="2026-10-01T00:00:00Z")
    write_dual_trained_model_dir(settings.models_dir, model_id="tcga_v4_old", created_at="2026-09-01T00:00:00Z")
    write_dual_trained_model_dir(settings.models_dir, model_id="tcga_v3_member", created_at="2026-10-05T00:00:00Z",
                                 variant="V3", deployment_status="ablation_member")
    by_id = {m["model_id"]: m for m in client.get("/api/models").json()}
    v0 = by_id[TRAINED_MODEL_ID]
    assert v0["fusion"] is None and v0["deployed"] is False and v0["variant"] == "V0"
    new = by_id["tcga_v4_new"]
    assert new["status"] == "available" and new["variant"] == "V4"
    assert new["fusion"] == "concat_channel_attention" and new["deployed"] is True
    assert new["encoder_ids"] == [CNN_ENCODER, TRANSFORMER_ENCODER]
    # a second deployed claim with an older created_at is not marked; a member is never deployed
    assert by_id["tcga_v4_old"]["deployed"] is False and by_id["tcga_v4_old"]["variant"] == "V4"
    assert by_id["tcga_v3_member"]["deployed"] is False
    assert [m for m in by_id.values() if m["deployed"]] == [new]  # at most one model is deployed

    # the flag comes from the validated card only: an unvalidated edit (wrong selected_by) clears it entirely
    import json
    card_path = settings.models_dir / "tcga_v4_new" / "model_card.json"
    card = json.loads(card_path.read_text())
    card["deployment"]["selected_by"] = "hand edited"
    card_path.write_text(json.dumps(card))
    after = {m["model_id"]: m for m in client.get("/api/models").json()}
    assert after["tcga_v4_new"]["deployed"] is False and after["tcga_v4_new"]["variant"] is None
    assert after["tcga_v4_old"]["deployed"] is True  # the newest VALID claim now wins


def test_models_expose_card_qualifiers(client, settings):
    import json

    from wsi_ai.models.model_card import card_calibration_note, card_refit_note

    write_trained_model_dir(settings.models_dir)  # best-epoch refit: only the calibration qualifier
    write_trained_model_dir(settings.models_dir, model_id="no_card_model", with_card=False)
    directory = write_dual_trained_model_dir(settings.models_dir, model_id="tcga_v4_new",
                                             created_at="2026-10-01T00:00:00Z")
    card = json.loads((directory / "model_card.json").read_text())
    by_id = {m["model_id"]: m for m in client.get("/api/models").json()}
    dual = by_id["tcga_v4_new"]
    assert dual["refit_note"] == card_refit_note(card) == next(
        x for x in card["limitations"] if x.startswith("The registered model was refit for a fixed "))
    assert "fixed 39 epochs" in dual["refit_note"]
    assert dual["calibration_note"] == card["calibration"]["qualification"] and dual["calibration_note"]
    v0 = by_id[TRAINED_MODEL_ID]
    assert v0["refit_note"] is None and v0["calibration_note"]
    bare = by_id["no_card_model"]
    assert bare["refit_note"] is None and bare["calibration_note"] is None  # no card: never a guess (WR-04)
    assert card_calibration_note(card) == dual["calibration_note"]


def test_invalid_dual_path_contract_listed_as_invalid(client, settings):
    write_dual_trained_model_dir(settings.models_dir, model_id="tcga_bad_roles", created_at="2026-10-01T00:00:00Z",
                                 swap_roles=True)
    (entry,) = client.get("/api/models").json()
    assert entry["model_id"] == "tcga_bad_roles" and entry["status"] == "invalid"
    assert entry["reason"] and "role" in entry["reason"]
    assert entry["deployed"] is False and entry["fusion"] is None and entry["refit_note"] is None


def test_api_process_does_not_import_torch(tmp_path, data_dir, wsi_path):
    """The FastAPI process stays free of PyTorch; heavy work lives in workers.

    09-08 (T-09-23): the subprocess also lists a synthetic dual-path contract with its validated card and reads a
    seeded 1.1.0-shaped result, so the new model/result fields cannot pull torch or timm in.

    10-01 (D-18, D-58): every data directory including the encoder weights is in tmp (``allow_synthetic_models``
    on, no real weights needed). The subprocess seeds one synthetic inference with ``write_synthetic_inference``
    and GETs every Phase 10 read route, each expecting 200, before checking the heavy modules. Phase 14 (14-03)
    extends this same test and keeps these GETs.

    14-03 (D-40): the module set comes from the shared ``FORBIDDEN_MODULES`` tuple and the settings from the
    D-17 factory kwargs; the assistant status route answers inside the guarded app.
    """
    import json

    from tests.test_import_guard import ABSENT_MODULES, FORBIDDEN_MODULES

    write_dual_trained_model_dir(tmp_path / "m", model_id="tcga_v4_dual", created_at="2026-10-01T00:00:00Z")
    payload = json.dumps(result_payload(
        "slide_placeholder", "inf_" + "d" * 16, model_id="tcga_v4_dual", model_architecture="dual_path_abmil",
        feature_cache_id=V11_RESULT_KEYS["feature_cache_ids"][0], pipeline_version="1.1.0", **V11_RESULT_KEYS))
    script = textwrap.dedent(f"""
        import json, sys
        from pathlib import Path
        from fastapi.testclient import TestClient
        from app.core.config import Settings
        from app.main import create_app
        from tests.settings_factory import settings_kwargs
        from tests.test_import_guard import ABSENT_MODULES, FORBIDDEN_MODULES
        from wsi_ai.inference.synthetic_fixture import write_synthetic_inference
        kw = settings_kwargs(
            Path(r"{tmp_path}"), Path(r"{data_dir}"), ai_worker_enabled=False,
            allow_synthetic_models=True, models_dir=Path(r"{tmp_path / 'm'}"))
        fixture = write_synthetic_inference(
            slide_path=Path(r"{wsi_path}"), data_dir=Path(r"{data_dir}"),
            processed_dir=kw["processed_dir"], models_dir=kw["models_dir"])
        s = Settings(**kw)
        with TestClient(create_app(s)) as c:
            sid = c.get("/api/slides").json()[0]["slide_id"]
            assert sid == fixture.slide_id
            # Every Phase 10 read route answers 200 on the seeded synthetic inference (D-11, D-46, D-57).
            inf = fixture.inference_id
            for url in [
                f"/api/inference/{{inf}}/attention/summary",
                f"/api/inference/{{inf}}/heatmap.png",
                f"/api/inference/{{inf}}/attention/cells",
                f"/api/inference/{{inf}}/overview.jpg?variant=original",
                f"/api/inference/{{inf}}/overview.jpg?variant=heatmap",
                f"/api/inference/{{inf}}/patches/0/image",
                f"/api/inference/{{inf}}/screening?lang=en",
                f"/api/models/{{fixture.model_id}}/card",
                "/api/assistant/safety-texts?lang=vi",
                "/api/assistant/status?lang=en",
                "/api/about/data",
            ]:
                got = c.get(url)
                assert got.status_code == 200, (url, got.status_code, got.text[:200])
            for url in ["/api/encoders", "/api/models", f"/api/slides/{{sid}}/analysis-status"]:
                assert c.get(url).status_code == 200, url
            # A synthetic dual-path contract and its card are listed (no torch/timm needed to read them).
            models = {{m["model_id"]: m for m in c.get("/api/models").json()}}
            dual = models["tcga_v4_dual"]
            assert dual["status"] == "available" and dual["fusion"] == "concat_channel_attention", dual
            assert dual["deployed"] is True and dual["variant"] == "V4" and dual["refit_note"], dual
            # A seeded 1.1.0-shaped result is read back with its per-part fields.
            result = json.loads({payload!r})
            result["slide_id"] = sid
            directory = kw["processed_dir"] / sid / "inference" / result["inference_id"]
            directory.mkdir(parents=True)
            (directory / "result.json").write_text(json.dumps(result))
            got = c.get("/api/inference/" + result["inference_id"]).json()
            assert got["status"] == "completed" and len(got["feature_ids"]) == 2, got
            assert got["result"]["model_fusion"] == "concat_channel_attention", got
            # Multi-encoder extraction (D-34): any 2xx/4xx answer is fine, the point is the import set.
            roi = {{"x": 0, "y": 0, "width": 1024, "height": 1024}}
            saved = c.post(f"/api/slides/{{sid}}/patches/extract", json={{
                "extraction": {{"resolution_mode": "native_level", "native_level": 0}}, "roi": roi}})
            assert saved.status_code == 200, saved.text
            posted = c.post(f"/api/slides/{{sid}}/features/extract", json={{
                "extraction_id": saved.json()["extraction_id"],
                "encoder_ids": ["resnet50_trunc_imagenet", "swin_tiny_in22k_imagenet"]}})
            assert posted.status_code < 500, posted.text
        for name in FORBIDDEN_MODULES:
            assert name not in sys.modules, f"{{name}} was imported by the API process"
        for name in ABSENT_MODULES:
            assert name not in sys.modules, f"{{name}} was imported by the API process"
        print("OK")
    """)
    proc = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True,
                          cwd=Path(__file__).resolve().parents[1], timeout=120)
    assert proc.returncode == 0 and "OK" in proc.stdout, proc.stderr[-2000:]


# --------------------------------------------------------------------------- pipeline-version fixture (09-02, R-47)
def test_pipeline_version_fixture_cases_validate_in_backend():
    """Every committed hand-off case (stored 1.0.0 and current 1.1.0 shapes) still validates as InferenceResult."""
    import json

    from app.schemas.analysis import InferenceResult

    path = REPO_ROOT / "src" / "ai" / "tests" / "fixtures" / "inference_pipeline_versions.json"
    document = json.loads(path.read_text(encoding="utf-8"))
    assert document["schema"] == "inference-pipeline-cases/1.0" and document["cases"]
    for case in document["cases"]:
        parsed = InferenceResult.model_validate(case["result"])
        assert parsed.inference_id == case["inference_id"] and parsed.slide_id == case["slide_id"]
        assert parsed.pipeline_version == case["result"]["pipeline_version"]


# ------------------------------------------------------- 14-01 Task 3 (D-08)
def test_job_info_priority_and_lane_fields(tmp_path, data_dir):
    """JobInfo carries the lane plus the stored priority (D-08)."""
    from app.schemas.analysis import JobInfo
    from app.services.analysis_service import _job_info
    from wsi_ai.workers.job_store import JobStore

    store = JobStore(tmp_path / "jobs" / "jobs.sqlite3")
    plain, _ = store.submit("feature_extraction", "slide_x", "k-plain", {})
    followed, _ = store.submit("insight_followup", "slide_x", "k-follow", {}, priority=20)
    pdf, _ = store.submit("report_pdf", "slide_x", "k-pdf", {}, priority=10)
    assert _job_info(plain).model_dump() == {
        **plain.public_dict(), "priority": 0, "lane": "gpu",
    }
    info = _job_info(followed)
    assert (info.priority, info.lane) == (20, "gpu")
    assert _job_info(pdf).lane == "cpu"
    assert JobInfo.model_fields["priority"].default == 0
    assert "lane" in JobInfo.model_fields
    # Specs carry the arbitration keys the worker central order reads (D-14).
    settings = ai_settings(tmp_path, data_dir)
    # The dead-port test env wins (R-40); the field default is the loopback server.
    assert settings.ollama_host == "http://127.0.0.1:9"
    assert Settings.model_fields["ollama_host"].default == "http://127.0.0.1:11434"
    assert settings.gpu_lease_wait_s == 1800.0
    assert settings.ai_max_concurrent_cpu_jobs == 1
    assert settings.gpu_lock_path is None


# ------------------------------------------------------- 20D-D4 Task 3: experimental M1 next to deployed V4
def write_experimental_m1_model_dir(models_dir: Path, *, model_id: str, created_at: str) -> Path:
    """A trained-provenance context_mil/mamba/phikon registry entry with an experimental card (JSON only).

    Synthetic summaries only; the registry and the card reader parse JSON, so no PyTorch is needed.
    """
    import json

    from wsi_ai.features.encoder_specs import ENCODER_SPECS
    from wsi_ai.models import model_card as model_card_module
    from wsi_ai.models.checkpoint import PROVENANCE_TRAINED, CheckpointContract
    from wsi_ai.models.model_card import (
        DEPLOYMENT_EXPERIMENTAL,
        HELD_OUT_NOT_EVALUATED,
        HELD_OUT_NOT_EVALUATED_STATUS,
        LICENSE_NOTICE_OWKIN_NC,
        SCOPE_STATEMENT_EN,
    )

    spec = ENCODER_SPECS["phikon_v2"]
    encoder = {"role": "primary", "encoder_id": "phikon_v2", "encoder_version": spec.encoder_version,
               "encoder_weights_sha256": "c" * 64, "preprocessing_fingerprint": "9762f2843cec828d",
               "embedding_dim": spec.embedding_dim, "license": spec.license}
    contract = CheckpointContract(
        model_id=model_id, model_version="0.0.1", architecture="context_mil",
        model_config={"in_dim": 1024, "num_classes": 2, "hidden_dim": 16, "attention_dim": 8,
                      "dropout": 0.0, "mixer": "mamba",
                      "mixer_config": {"direction": "bi", "positional_encoding": False,
                                       "scan_backend": "kernel"},
                      "max_full_bag": 4096},
        task={"task_id": "tcga_nsclc_luad_lusc", "task_name": "NSCLC histological subtype: LUAD vs LUSC",
              "label_mapping": {"LUAD": 0, "LUSC": 1}, "num_classes": 2, "prediction_unit": "slide"},
        embedding_dim=1024, format_version="1.2",
        encoder={k: encoder[k] for k in ("encoder_id", "encoder_version", "encoder_weights_sha256",
                                        "preprocessing_fingerprint")},
        encoders=[encoder],
        patch_extraction={"resolution_mode": "native_level", "output_width": 256, "output_height": 256,
                          "target_mpp_x": None, "target_mpp_y": None, "native_level": 0},
        feature_algorithm={"name": "frozen_encoder_patch_features", "version": "1.0.0"},
        training={"cv": {"n_units": 15, "cv_split_sha256": "d" * 64},
                  "refit": {"train_n": 800, "inner_val_n": 100, "seed": 7, "rule": "fixed_epochs",
                            "weights": "final_epoch", "epochs": 2}},
        software={"python": "3.12.0"}, provenance=PROVENANCE_TRAINED, weights_sha256=CARD_WEIGHTS_SHA,
        calibration=dict(_CARD_CALIBRATION), created_at=created_at,
        requires_coords=True, coord_unit="grid", ordering="hilbert",
        supports_exact_contribution=True, permutation_invariant=True,
    )
    assert contract.validate() == []
    encoders = model_card_module._encoders_block(contract, v11=True)
    card = {
        "schema": "model-card/1.1",
        "model": {"model_id": model_id, "model_version": "0.0.1", "created_at": created_at,
                  "weights_sha256": CARD_WEIGHTS_SHA, "weights_sha256_prefix": CARD_WEIGHTS_SHA[:12],
                  "contract_sha256": "b" * 64, "variant": None, "architecture": "context_mil",
                  "architecture_description": model_card_module.describe_architecture(contract),
                  "fusion": None},
        "encoders": encoders,
        "task": {"task_id": "tcga_nsclc_luad_lusc", "task_name": "NSCLC histological subtype: LUAD vs LUSC",
                 "class_names": ["LUAD", "LUSC"], "class_display_names": None, "vi_status": "UNVERIFIED",
                 "scope_statement": {"en": SCOPE_STATEMENT_EN, "vi": None}},
        "protocol": {"cv": dict(contract.training["cv"]), "refit": dict(contract.training["refit"]),
                     "eval_protocol_sha256": "f" * 64, "lr": {"value": 1e-4}},
        "cv_estimate": {"metric": "roc_auc", "mean": 0.84, "sd": 0.06, "ci95": [0.76, 0.91],
                        "ci_method": "corrected_repeated_cv_t", "J": 15,
                        "label": "model-selection estimate (CV, 15 units); not selected under ADR-75"},
        "metrics": {"cv": {"roc_auc": {"mean": 0.84}}, "pooled_oof": {"roc_auc": 0.83}},
        "held_out_test": {"status": HELD_OUT_NOT_EVALUATED_STATUS, "text": HELD_OUT_NOT_EVALUATED,
                          "test_access_count": 0},
        "calibration": {**dict(_CARD_CALIBRATION), "at_bound": False},
        "confidence_bands": None,
        "honesty_level": "TRAINED-ON-REAL",
        "honesty_note": "CV model-selection estimate; held-out test not yet evaluated",
        "limitations": ["Synthetic test assembly; carries no diagnostic meaning."],
        "provenance": {"run_honesty_levels": {"cv": "TRAINED-ON-REAL", "refit": "TRAINED-ON-REAL"}},
        "deployment": {"status": DEPLOYMENT_EXPERIMENTAL, "eval_protocol_sha256": "f" * 64},
        "inference_overrides": {"mixer_config.scan_backend": "reference"},
        "parity_note": "Reference scan matches the kernel within atol 2e-3 (K-03a).",
        "license_notice": LICENSE_NOTICE_OWKIN_NC,
    }
    assert model_card_module.validate_model_card(card, contract=contract) == []
    directory = models_dir / model_id
    directory.mkdir(parents=True)
    (directory / "checkpoint.json").write_text(json.dumps(contract.to_dict()))
    (directory / "model_card.json").write_text(json.dumps(card))
    return directory


def test_models_expose_experimental_m1_beside_deployed_v4(client, settings):
    write_dual_trained_model_dir(settings.models_dir, model_id="tcga_v4_new", created_at="2026-10-01T00:00:00Z")
    # The M1 card is newer than the V4 claim: an experimental card must still never become the deployed claim.
    write_experimental_m1_model_dir(settings.models_dir, model_id="tcga_nsclc_m1_context_mil_mamba_phikonv2_v1",
                                    created_at="2026-12-01T00:00:00Z")
    by_id = {m["model_id"]: m for m in client.get("/api/models").json()}
    m1 = by_id["tcga_nsclc_m1_context_mil_mamba_phikonv2_v1"]
    assert m1["status"] == "available" and m1["experimental"] is True and m1["deployed"] is False
    assert m1["variant"] is None and m1["encoder_ids"] == ["phikon_v2"]
    assert m1["inference_override_note"] == (
        "Recorded inference override: mixer_config.scan_backend -> reference. "
        "Reference scan matches the kernel within atol 2e-3 (K-03a)."
    )
    v4 = by_id["tcga_v4_new"]
    assert v4["deployed"] is True and v4["experimental"] is False and v4["inference_override_note"] is None
    assert [m for m in by_id.values() if m["deployed"]] == [v4]


# --------------------------------------------------------------------------- Phase 22: one-click analysis and cancel
FAKE_WORKER = [sys.executable, str(Path(__file__).with_name("fake_worker.py"))]


def _allow_any_patches_and_encoder(monkeypatch):
    """The fixture model needs real encoder weights; these tests are about orchestration, not about the encoder."""
    spec = get_encoder_spec(DEFAULT_ENCODER_ID)
    monkeypatch.setattr("app.services.analysis_service.AnalysisService._encoder", lambda _self, _id: (spec, "x"))


@pytest.fixture
def analyze_client(tmp_path, data_dir, wsi_path, monkeypatch):
    settings = ai_settings(tmp_path, data_dir, allow_synthetic_models=True, encoder_weights_dir=tmp_path / "none")
    _allow_any_patches_and_encoder(monkeypatch)
    monkeypatch.setattr("app.services.analysis_service.check_patch_compatibility", lambda *_: [])
    monkeypatch.setattr("app.services.job_service.DEFAULT_WORKER_COMMAND", FAKE_WORKER)
    monkeypatch.setitem(globals(), "REAL_WEIGHTS", tmp_path / "none")
    with make_client(settings) as c:
        c.app.state.analysis_service.jobs._lane_limits["gpu"] = 0  # jobs stay queued: no worker is needed here
        write_synthetic_checkpoint(settings.models_dir, c, None, None)
        yield c


def test_analyze_goes_from_a_slide_to_one_prediction_job(analyze_client):
    c = analyze_client
    sid = c.get("/api/slides").json()[0]["slide_id"]
    assert c.get(f"/api/slides/{sid}/patch-extractions").json() == []
    first = c.post(f"/api/slides/{sid}/analyze", json={"model_id": "synthetic_abmil"})
    assert first.status_code == 202, first.text
    again = c.post(f"/api/slides/{sid}/analyze", json={"model_id": "synthetic_abmil"})
    assert again.json()["job"]["job_id"] == first.json()["job"]["job_id"]  # pressing twice is one job
    status = c.get(f"/api/slides/{sid}/analysis-status").json()
    assert [j["job_type"] for j in status["active_jobs"]] == ["inference"]
    assert len(status["patch_extractions"]) == 1 and status["patch_extractions"][0]["tissue_mask_id"]
    assert "/" not in str(first.json()["job"])  # no paths

    cancelled = c.post(f"/api/jobs/{first.json()['job']['job_id']}/cancel")
    assert cancelled.status_code == 200 and cancelled.json()["error_code"] == "cancelled"
    retry = c.post(f"/api/slides/{sid}/analyze", json={"model_id": "synthetic_abmil"})
    assert retry.status_code == 202 and retry.json()["job"]["job_id"] != first.json()["job"]["job_id"]
    assert len(c.get(f"/api/slides/{sid}/patch-extractions").json()) == 1  # the saved patches are used again


def test_analyze_ignores_patches_of_a_region_or_without_a_tissue_mask(analyze_client):
    c = analyze_client
    sid = c.get("/api/slides").json()[0]["slide_id"]
    region = save_extraction(c, sid)
    r = c.post(f"/api/slides/{sid}/analyze", json={"model_id": "synthetic_abmil"})
    assert r.status_code == 202
    ids = [e["extraction_id"] for e in c.get(f"/api/slides/{sid}/patch-extractions").json()]
    assert region in ids and len(ids) == 2


def test_analyze_refuses_before_any_slide_work(analyze_client, monkeypatch):
    c = analyze_client
    sid = c.get("/api/slides").json()[0]["slide_id"]
    monkeypatch.setattr(c.app.state.tissue_service, "generate_mask", lambda *_: pytest.fail("slide work started"))
    for body in ({"model_id": "nope"}, None):  # unknown, and no deployed model to fall back to
        r = c.post(f"/api/slides/{sid}/analyze", json=body)
        assert r.status_code == 404 and r.json()["error"]["code"] == "model_unavailable"
    assert c.post(f"/api/slides/{sid}/analyze", json={"model_id": "../x"}).status_code == 422
    assert c.post("/api/slides/slide_0000000000000000/analyze").status_code == 404


def test_cancel_route_refuses_unknown_and_assistant_jobs(client, slide_id):
    assert client.post("/api/jobs/not-a-job/cancel").status_code == 404
    job, _ = client.app.state.analysis_service.jobs.store.submit("report_pdf", slide_id, "r", {})
    r = client.post(f"/api/jobs/{job.job_id}/cancel")
    assert r.status_code == 409 and r.json()["error"]["code"] == "job_not_cancellable"


def test_fixed_split_model_is_named_by_its_deployment_block():
    """P1 has no V-variant in ``model``: the public ``variant`` (and so the label) comes from ``deployment``."""
    from app.services.analysis_service import _card_public_fields

    deployment = {"status": "deployed", "variant_id": "P1"}
    fields = _card_public_fields({"model": {"variant": None}, "deployment": deployment})
    assert fields["variant"] == "P1" and fields["deployed"] is True
    assert _card_public_fields({"model": {"variant": "V4"}, "deployment": deployment})["variant"] == "V4"
