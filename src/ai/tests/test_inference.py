"""WSI-level inference pipeline and predictor.

The checkpoints used here are randomly initialized SYNTHETIC fixtures (marked
``provenance=synthetic_test_fixture`` and only loadable with
``allow_synthetic_models=True``). Their outputs verify the plumbing —
compatibility checks, caching, persistence, determinism — and carry no
diagnostic meaning.
"""

from __future__ import annotations

import os

import h5py
import numpy as np
import pytest
import torch
from conftest import REAL_ENCODER_WEIGHTS_DIR, requires_real_encoder
from wsi_ai.features.encoder import EncoderUnavailableError
from wsi_ai.features.encoder_specs import DEFAULT_ENCODER_ID, encoder_availability, get_encoder_spec
from wsi_ai.features.extractor import FeatureExtractionConfig, StaleManifestError
from wsi_ai.features.feature_store import (
    FEATURE_ALGORITHM,
    FEATURE_ALGORITHM_VERSION,
    features_root,
)
from wsi_ai.inference.pipeline import SlideInferenceRequest, run_slide_inference
from wsi_ai.inference.predictor import MILPredictor
from wsi_ai.inference.results import INFERENCE_ATTENTION, inference_dir, load_inference_result
from wsi_ai.models.abmil import ABMIL, ABMILConfig, EmptyBagError
from wsi_ai.models.checkpoint import (
    PROVENANCE_SYNTHETIC,
    CheckpointContract,
    IncompatibleCheckpointError,
    patch_signature,
    save_checkpoint,
    software_versions,
)
from wsi_ai.models.model_registry import ModelNotFoundError, ModelRegistry
from wsi_ai.runtime.device import resolve_device

CPU = FeatureExtractionConfig(batch_size=8, num_workers=0, device="cpu")


def synthetic_contract(manifest, model_id="synthetic_abmil", **overrides) -> CheckpointContract:
    spec = get_encoder_spec(DEFAULT_ENCODER_ID)
    avail = encoder_availability(spec, REAL_ENCODER_WEIGHTS_DIR)
    base = dict(
        model_id=model_id,
        model_version="0.0.0-synthetic",
        architecture="abmil",
        model_config=ABMILConfig(in_dim=1024, num_classes=2).to_dict(),
        task={"task_id": "synthetic_task", "task_name": "Synthetic plumbing test",
              "label_mapping": {"synthetic_a": 0, "synthetic_b": 1}, "num_classes": 2, "prediction_unit": "slide"},
        embedding_dim=1024,
        encoder={
            "encoder_id": spec.encoder_id, "encoder_version": spec.encoder_version,
            "encoder_weights_sha256": avail["weights_sha256"] or "missing",
            "preprocessing_fingerprint": spec.preprocessing.fingerprint(),
        },
        patch_extraction=patch_signature(manifest.extraction_config),
        feature_algorithm={"name": FEATURE_ALGORITHM, "version": FEATURE_ALGORITHM_VERSION},
        training={"note": "randomly initialized synthetic fixture; not trained"},
        software=software_versions(),
        provenance=PROVENANCE_SYNTHETIC,
    )
    base.update(overrides)
    return CheckpointContract(**base)


def save_synthetic(models_dir, manifest, **overrides):
    torch.manual_seed(0)
    contract = synthetic_contract(manifest, **overrides)
    save_checkpoint(models_dir / contract.model_id, contract, ABMIL(ABMILConfig.from_dict(contract.model_config)))
    return contract


def request_for(manifest, slide_path, processed_dir, models_dir, **kw):
    base = dict(
        slide_id=manifest.slide_id,
        slide_path=slide_path,
        extraction_dir=manifest.directory,
        model_id="synthetic_abmil",
        processed_dir=processed_dir,
        models_dir=models_dir,
        encoder_weights_dir=REAL_ENCODER_WEIGHTS_DIR,
        extraction=CPU,
        allow_synthetic_models=True,
    )
    base.update(kw)
    return SlideInferenceRequest(**base)


class TestPredictor:
    def _predictor(self, tmp_path):
        from test_abmil_and_checkpoint import CFG, make_contract

        save_checkpoint(tmp_path / "synthetic_model", make_contract(), ABMIL(CFG))
        reg = ModelRegistry(tmp_path, allow_synthetic=True)
        return MILPredictor.from_registry(reg, "synthetic_model", "cpu", instance_chunk_size=64)

    def test_full_bag_prediction_is_deterministic(self, tmp_path):
        pred = self._predictor(tmp_path)
        emb = np.random.default_rng(0).normal(size=(300, 32)).astype(np.float32)
        a, b = pred.predict(emb), pred.predict(emb)
        assert np.array_equal(a.probabilities, b.probabilities)
        assert a.probabilities.sum() == pytest.approx(1.0, abs=1e-6)
        assert a.attention.shape == (300,)
        assert a.predicted_class in ["a", "b", "c"]

    def test_empty_and_wrong_dim(self, tmp_path):
        pred = self._predictor(tmp_path)
        with pytest.raises(EmptyBagError):
            pred.predict(np.zeros((0, 32), np.float32))
        with pytest.raises(IncompatibleCheckpointError):
            pred.predict(np.zeros((5, 16), np.float32))


def test_multi_encoder_contract_refused_before_extraction(manifest, slide_path, processed_dir, tmp_path, monkeypatch):
    """D-25: a two-encoder checkpoint is refused right after load_contract, before any GPU/extraction work."""
    from wsi_ai.inference import pipeline
    from wsi_ai.workers.analysis_worker import classify_error

    base = synthetic_contract(manifest)
    second = {
        "role": "part1", "encoder_id": "test_tiny_cnn", "encoder_version": "0.0.1",
        "encoder_weights_sha256": "synthetic-test-weights", "preprocessing_fingerprint": "fp",
        "embedding_dim": 8, "license": None,
    }
    first = {"role": "part0", **{k: base.encoder[k] for k in (
        "encoder_id", "encoder_version", "encoder_weights_sha256", "preprocessing_fingerprint")},
        "embedding_dim": 1024, "license": None}
    save_synthetic(
        tmp_path / "models", manifest, format_version="1.1", encoders=[first, second],
        embedding_dim=1032, model_config=ABMILConfig(in_dim=1032, num_classes=2).to_dict(),
    )

    def _fail(*_a, **_k):
        raise AssertionError("feature extraction / encoder loading must not be reached")

    monkeypatch.setattr(pipeline, "load_encoder", _fail)
    monkeypatch.setattr(pipeline, "extract_features", _fail)
    monkeypatch.setattr(pipeline, "resolve_device", _fail)
    with pytest.raises(IncompatibleCheckpointError) as exc_info:
        run_slide_inference(request_for(manifest, slide_path, processed_dir, tmp_path / "models"))
    assert str(exc_info.value) == "Multi-encoder inference is not available in this version."
    assert classify_error(exc_info.value)[0] == "incompatible_model"
    assert not features_root(processed_dir, manifest.slide_id).exists()
    assert not inference_dir(processed_dir, manifest.slide_id, "inf_" + "0" * 16).parent.exists()


@requires_real_encoder
class TestPipeline:
    def test_end_to_end_mechanics(self, manifest, slide_path, processed_dir, tmp_path):
        models = tmp_path / "models"
        save_synthetic(models, manifest)
        stages = []
        result = run_slide_inference(
            request_for(manifest, slide_path, processed_dir, models), progress=lambda s, d, t: stages.append(s)
        )
        assert result["status"] == "completed"
        assert result["model_provenance"] == PROVENANCE_SYNTHETIC
        assert result["patch_count"] == manifest.patch_count
        assert set(result["class_probabilities"]) == {"synthetic_a", "synthetic_b"}
        assert sum(result["class_probabilities"].values()) == pytest.approx(1.0, abs=1e-5)
        assert result["predicted_class"] in result["class_names"]
        assert result["encoder_category"] == "ImageNet-pretrained engineering baseline"
        assert result["feature_cache_hit"] is False
        assert "feature_extraction" in stages and "completed" in stages

        with h5py.File(inference_dir(processed_dir, manifest.slide_id, result["inference_id"]) / INFERENCE_ATTENTION) as f:
            att = f["attention"][()]
            assert att.shape == (manifest.patch_count,)
            assert np.array_equal(f["x_level0"][()], manifest.x_level0)
            assert att.sum() == pytest.approx(1.0, abs=1e-5)

        again = run_slide_inference(request_for(manifest, slide_path, processed_dir, models))
        assert again["reused_existing_result"] is True
        assert again["inference_id"] == result["inference_id"]
        assert again["class_probabilities"] == result["class_probabilities"]
        assert load_inference_result(processed_dir, manifest.slide_id, result["inference_id"])["status"] == "completed"

    def test_features_reused_across_models(self, manifest, slide_path, processed_dir, tmp_path):
        models = tmp_path / "models"
        save_synthetic(models, manifest)
        save_synthetic(models, manifest, model_id="synthetic_abmil_2")
        first = run_slide_inference(request_for(manifest, slide_path, processed_dir, models))
        second = run_slide_inference(request_for(manifest, slide_path, processed_dir, models, model_id="synthetic_abmil_2"))
        assert second["feature_cache_hit"] is True
        assert second["feature_cache_id"] == first["feature_cache_id"]
        assert second["inference_id"] != first["inference_id"]

    def test_synthetic_model_refused_without_flag(self, manifest, slide_path, processed_dir, tmp_path):
        save_synthetic(tmp_path / "models", manifest)
        with pytest.raises(ModelNotFoundError):
            run_slide_inference(request_for(manifest, slide_path, processed_dir, tmp_path / "models",
                                            allow_synthetic_models=False))

    def test_missing_model(self, manifest, slide_path, processed_dir, tmp_path):
        with pytest.raises(ModelNotFoundError, match="training/checkpoint required"):
            run_slide_inference(request_for(manifest, slide_path, processed_dir, tmp_path / "empty"))

    def test_incompatible_patch_definition_checked_before_extraction(self, manifest, slide_path, processed_dir, tmp_path):
        sig = {**patch_signature(manifest.extraction_config), "output_width": 224, "output_height": 224}
        save_synthetic(tmp_path / "models", manifest, patch_extraction=sig)
        with pytest.raises(IncompatibleCheckpointError, match="output_width"):
            run_slide_inference(request_for(manifest, slide_path, processed_dir, tmp_path / "models"))
        assert not features_root(processed_dir, manifest.slide_id).exists()

    def test_encoder_weights_mismatch(self, manifest, slide_path, processed_dir, tmp_path):
        c = synthetic_contract(manifest)
        save_synthetic(tmp_path / "models", manifest, encoder={**c.encoder, "encoder_weights_sha256": "0" * 64})
        with pytest.raises(IncompatibleCheckpointError, match="weights"):
            run_slide_inference(request_for(manifest, slide_path, processed_dir, tmp_path / "models"))

    def test_encoder_not_installed(self, manifest, slide_path, processed_dir, tmp_path):
        save_synthetic(tmp_path / "models", manifest)
        with pytest.raises(EncoderUnavailableError):
            run_slide_inference(request_for(manifest, slide_path, processed_dir, tmp_path / "models",
                                            encoder_weights_dir=tmp_path / "no_weights"))

    def test_stale_manifest(self, manifest, slide_path, processed_dir, tmp_path):
        save_synthetic(tmp_path / "models", manifest)
        os.utime(slide_path, ns=(5, 5))
        with pytest.raises(StaleManifestError):
            run_slide_inference(request_for(manifest, slide_path, processed_dir, tmp_path / "models"))

    def test_device_is_reported(self, manifest, slide_path, processed_dir, tmp_path):
        save_synthetic(tmp_path / "models", manifest)
        result = run_slide_inference(request_for(manifest, slide_path, processed_dir, tmp_path / "models"))
        assert result["device"]["device"] == resolve_device("cpu").device
        assert result["runtime"]["mil_inference_seconds"] >= 0
