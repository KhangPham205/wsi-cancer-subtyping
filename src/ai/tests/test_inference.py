"""WSI-level inference pipeline and predictor.

The checkpoints used here are randomly initialized SYNTHETIC fixtures (marked
``provenance=synthetic_test_fixture`` and only loadable with
``allow_synthetic_models=True``). Their outputs verify the plumbing —
compatibility checks, caching, persistence, determinism — and carry no
diagnostic meaning.
"""

from __future__ import annotations

import json
import os

import h5py
import numpy as np
import pytest
import torch
from conftest import REAL_ENCODER_WEIGHTS_DIR, requires_real_encoder
from test_worker import Synthetic
from wsi_ai.features.encoder import EncoderUnavailableError
from wsi_ai.features.encoder_specs import DEFAULT_ENCODER_ID, encoder_availability, get_encoder_spec
from wsi_ai.features.extractor import FeatureExtractionConfig, StaleManifestError
from wsi_ai.features.feature_store import (
    FEATURE_ALGORITHM,
    FEATURE_ALGORITHM_VERSION,
    features_root,
)
from wsi_ai.inference import pipeline
from wsi_ai.inference.pipeline import SlideInferenceRequest, run_slide_inference
from wsi_ai.inference.predictor import MILPredictor, Prediction
from wsi_ai.inference.results import (
    INFERENCE_ATTENTION,
    INFERENCE_PIPELINE_VERSION,
    compute_inference_id,
    inference_dir,
    load_inference_result,
    model_confidence,
    verify_inference_artifacts,
)
from wsi_ai.models.abmil import ABMIL, ABMILConfig, EmptyBagError
from wsi_ai.models.checkpoint import (
    PROVENANCE_SYNTHETIC,
    CheckpointContract,
    IncompatibleCheckpointError,
    patch_signature,
    save_checkpoint,
    software_versions,
)
from wsi_ai.models.dual_path import DualPathABMIL, DualPathABMILConfig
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


def _softmax(z: np.ndarray) -> np.ndarray:
    z = np.asarray(z, dtype=np.float64)
    e = np.exp(z - z.max())
    return e / e.sum()


def _keys_at_any_depth(obj) -> set[str]:
    keys: set[str] = set()
    if isinstance(obj, dict):
        for k, v in obj.items():
            keys.add(k)
            keys |= _keys_at_any_depth(v)
    elif isinstance(obj, list):
        for v in obj:
            keys |= _keys_at_any_depth(v)
    return keys


def _temperature_calibration(temperature: float) -> dict:
    return {"method": "temperature", "temperature": temperature, "fitted_on": "pooled_oof_logits"}


class TestCalibratedConfidence:
    def test_prediction_calibrated_probabilities_is_temperature_softmax(self):
        logits = np.array([2.0, -1.0, 0.5], dtype=np.float32)
        pred = Prediction(probabilities=_softmax(logits), predicted_index=0, predicted_class="a",
                          logits=logits, attention=np.ones(3))
        for temperature in (0.5, 1.0, 2.0, 7.3):
            cal = pred.calibrated_probabilities(temperature)
            assert np.allclose(cal, _softmax(logits.astype(np.float64) / temperature), atol=1e-9)
            assert cal.sum() == pytest.approx(1.0, abs=1e-6)
            assert int(cal.argmax()) == int(logits.argmax())
        for bad in (0.0, -1.0, float("nan"), float("inf"), True, "2"):
            with pytest.raises(ValueError):
                pred.calibrated_probabilities(bad)

    def test_model_confidence_helper_calibrated_raw_and_legacy(self):
        raw = {"LUAD": 0.9, "LUSC": 0.1}
        cal = {"LUAD": 0.7, "LUSC": 0.3}
        base = {"predicted_class": "LUAD", "class_probabilities": raw}
        assert model_confidence({**base, "calibrated_class_probabilities": cal}) == (0.7, True)
        assert model_confidence({**base, "calibrated_class_probabilities": None}) == (0.9, False)
        assert model_confidence(dict(base)) == (0.9, False)  # legacy result without the keys

    @requires_real_encoder
    def test_calibrated_probabilities_when_contract_has_temperature(self, manifest, slide_path, processed_dir, tmp_path):
        models = tmp_path / "models"
        contract = save_synthetic(models, manifest, calibration=_temperature_calibration(2.0))
        result = run_slide_inference(request_for(manifest, slide_path, processed_dir, models))
        names = result["class_names"]
        raw = np.array([result["class_probabilities"][n] for n in names])
        cal = np.array([result["calibrated_class_probabilities"][n] for n in names])
        assert result["calibration"] == {"method": "temperature", "temperature": 2.0, "source": "checkpoint"}
        assert cal.sum() == pytest.approx(1.0, abs=1e-6)
        assert int(cal.argmax()) == int(raw.argmax())
        assert names[int(cal.argmax())] == result["predicted_class"]
        # softmax(logits / T) recovered from the raw softmax: log p = logits - logsumexp
        assert np.allclose(cal, _softmax(np.log(raw) / 2.0), atol=1e-5)
        assert cal.tolist() != raw.tolist()
        assert model_confidence(result) == (result["calibrated_class_probabilities"][result["predicted_class"]], True)

        stored = load_inference_result(processed_dir, manifest.slide_id, result["inference_id"])
        assert "calibrated" not in _keys_at_any_depth(stored)
        assert INFERENCE_PIPELINE_VERSION == "1.0.0" and stored["pipeline_version"] == "1.0.0"
        assert result["inference_id"] == compute_inference_id(
            result["feature_cache_id"], contract.model_id, contract.weights_sha256 or ""
        )

    @requires_real_encoder
    def test_calibrated_probabilities_use_checkpoint_temperature(self, manifest, slide_path, processed_dir, tmp_path):
        models = tmp_path / "models"
        save_synthetic(models, manifest, calibration=_temperature_calibration(2.0))
        result = run_slide_inference(request_for(manifest, slide_path, processed_dir, models))
        names = result["class_names"]
        logits = np.array([result["class_logits"][n] for n in names])
        raw = np.array([result["class_probabilities"][n] for n in names])
        cal = np.array([result["calibrated_class_probabilities"][n] for n in names])
        assert np.allclose(cal, _softmax(logits / 2.0), atol=1e-9)
        assert np.allclose(raw, _softmax(logits), atol=1e-6)  # class_probabilities stays the raw softmax
        assert int(cal.argmax()) == int(raw.argmax())
        assert model_confidence(result) == (result["calibrated_class_probabilities"][result["predicted_class"]], True)
        stored = load_inference_result(processed_dir, manifest.slide_id, result["inference_id"])
        assert "calibrated" not in _keys_at_any_depth(stored)
        assert stored["class_logits"] == result["class_logits"]  # raw (pre-temperature) logits are stored

    @requires_real_encoder
    def test_no_calibration_keys_without_temperature(self, manifest, slide_path, processed_dir, tmp_path):
        models = tmp_path / "models"
        save_synthetic(models, manifest)
        result = run_slide_inference(request_for(manifest, slide_path, processed_dir, models))
        assert "calibration" in result and result["calibration"] is None
        assert "calibrated_class_probabilities" in result and result["calibrated_class_probabilities"] is None
        stored = load_inference_result(processed_dir, manifest.slide_id, result["inference_id"])
        assert stored["calibration"] is None and stored["calibrated_class_probabilities"] is None
        assert "calibrated" not in _keys_at_any_depth(stored)
        assert model_confidence(result) == (result["class_probabilities"][result["predicted_class"]], False)

    @requires_real_encoder
    def test_calibrated_keys_follow_class_order_and_ties(self, manifest, slide_path, processed_dir, tmp_path):
        models = tmp_path / "models"
        torch.manual_seed(0)
        label_mapping = {"zeta": 0, "alpha": 1}  # class index order differs from alphabetical order
        contract = synthetic_contract(
            manifest,
            task={"task_id": "synthetic_task", "task_name": "Synthetic plumbing test",
                  "label_mapping": label_mapping, "num_classes": 2, "prediction_unit": "slide"},
            calibration=_temperature_calibration(3.0),
        )
        model = ABMIL(ABMILConfig.from_dict(contract.model_config))
        with torch.no_grad():  # zero head -> identical logits for every bag -> exact tie
            model.classifier.weight.zero_()
            model.classifier.bias.zero_()
        save_checkpoint(models / contract.model_id, contract, model)
        result = run_slide_inference(request_for(manifest, slide_path, processed_dir, models))
        assert list(result["class_probabilities"]) == ["zeta", "alpha"]
        assert list(result["calibrated_class_probabilities"]) == ["zeta", "alpha"]
        assert result["class_names"] == ["zeta", "alpha"]
        for probs in (result["class_probabilities"], result["calibrated_class_probabilities"]):
            assert probs["zeta"] == pytest.approx(0.5, abs=1e-9) and probs["alpha"] == pytest.approx(0.5, abs=1e-9)
        assert result["predicted_class"] == "zeta" and result["predicted_index"] == 0  # tie -> lower index
        assert model_confidence(result) == (result["calibrated_class_probabilities"]["zeta"], True)


class DualEnv:
    """Two synthetic torch-backend encoders (one extraction) plus a registered synthetic dual-path checkpoint.

    Reuses the Phase 8 ``Synthetic`` fixture of ``test_worker`` and also routes the pipeline's own
    ``load_encoder`` to it. Everything here is SYNTHETIC: plumbing only, no diagnostic meaning.
    """

    IDS = ("syn_enc_a", "syn_enc_b")
    ROLES = ("cnn", "transformer")

    def __init__(self, monkeypatch, tmp_path, manifest, slide_path, processed_dir, **spec_overrides):
        self.syn = Synthetic(monkeypatch, tmp_path, ids=self.IDS, **spec_overrides)
        monkeypatch.setattr(pipeline, "load_encoder", self.syn._load)
        self.pipeline = pipeline
        self.monkeypatch = monkeypatch
        self.manifest, self.slide_path, self.processed_dir = manifest, slide_path, processed_dir
        self.models = tmp_path / "models"
        self.calls: list[list[str]] = []
        real_multi = pipeline.extract_features_multi

        def spy(**kwargs):
            self.calls.append([enc.encoder_id for enc in kwargs["encoders"]])
            return real_multi(**kwargs)

        monkeypatch.setattr(pipeline, "extract_features_multi", spy)

    def parts(self) -> list[dict]:
        out = []
        for role, encoder_id in zip(self.ROLES, self.IDS, strict=True):
            spec, sha = self.syn.encoders[encoder_id]
            out.append({
                "role": role, "encoder_id": encoder_id, "encoder_version": spec.encoder_version,
                "encoder_weights_sha256": sha, "preprocessing_fingerprint": spec.preprocessing.fingerprint(),
                "embedding_dim": spec.embedding_dim, "license": None,
            })
        return out

    def save(self, model_id="synthetic_dual", fusion="concat_channel_attention", parts=None):
        parts = parts or self.parts()
        dims = tuple(p["embedding_dim"] for p in parts)
        cfg = DualPathABMILConfig(
            in_dim=sum(dims), num_classes=2, hidden_dim=16, attention_dim=8,
            branch_roles=self.ROLES, branch_dims=dims, align_dim=8, fusion=fusion,
        )
        contract = CheckpointContract(
            model_id=model_id, model_version="0.0.0-synthetic", architecture="dual_path_abmil",
            model_config=cfg.to_dict(), embedding_dim=sum(dims), format_version="1.1", encoders=parts,
            task={"task_id": "synthetic_task", "task_name": "Synthetic plumbing test",
                  "label_mapping": {"synthetic_a": 0, "synthetic_b": 1}, "num_classes": 2,
                  "prediction_unit": "slide"},
            encoder={k: parts[0][k] for k in (
                "encoder_id", "encoder_version", "encoder_weights_sha256", "preprocessing_fingerprint")},
            patch_extraction=patch_signature(self.manifest.extraction_config),
            feature_algorithm={"name": FEATURE_ALGORITHM, "version": FEATURE_ALGORITHM_VERSION},
            training={"note": "randomly initialized synthetic fixture; not trained"},
            software=software_versions(), provenance=PROVENANCE_SYNTHETIC,
        )
        torch.manual_seed(0)
        save_checkpoint(self.models / model_id, contract, DualPathABMIL(cfg))
        return contract

    def request(self, model_id="synthetic_dual"):
        return request_for(
            self.manifest, self.slide_path, self.processed_dir, self.models,
            model_id=model_id, encoder_weights_dir=self.syn.weights_dir,
        )

    def run(self, model_id="synthetic_dual", progress=None):
        return run_slide_inference(self.request(model_id), progress=progress)

    def precache(self, *encoder_ids):
        for encoder_id in encoder_ids:
            self.syn.precache(encoder_id, self.manifest, self.slide_path, self.processed_dir)


@pytest.fixture
def dual(monkeypatch, tmp_path, manifest, slide_path, processed_dir):
    return DualEnv(monkeypatch, tmp_path, manifest, slide_path, processed_dir)


class TestMultiEncoderPipeline:
    """D-19..D-21: ``run_slide_inference`` serves multi-part (dual-path) checkpoints."""

    def test_dual_path_end_to_end_mechanics(self, dual, manifest, processed_dir):
        """Tracer (09-07): a V4 checkpoint predicts from two branch caches and writes multi-part 1.1 artifacts."""
        from wsi_ai.features.feature_store import list_feature_caches

        contract = dual.save()
        stages: list[str] = []
        result = dual.run(progress=lambda stage, done, total: stages.append(stage))

        assert result["status"] == "completed"
        assert result["encoder_ids"] == list(dual.IDS) and result["encoder_id"] == dual.IDS[0]
        assert len(result["feature_cache_ids"]) == 2 and len(set(result["feature_cache_ids"])) == 2
        assert result["feature_cache_id"] == result["feature_cache_ids"][0]
        assert result["feature_cache_hits"] == [False, False] and result["feature_cache_hit"] is False
        assert result["bag_feature_key"] == "+".join(result["feature_cache_ids"])
        assert result["inference_id"] == compute_inference_id(
            result["bag_feature_key"], contract.model_id, contract.weights_sha256 or ""
        )
        assert result["pipeline_version"] == INFERENCE_PIPELINE_VERSION
        assert result["model_architecture"] == "dual_path_abmil"
        assert result["model_fusion"] == "concat_channel_attention"
        assert result["has_class_contribution"] is True
        assert result["class_contribution_residual_max"] <= 1e-5
        assert result["patch_count"] == manifest.patch_count
        assert result["runtime"]["feature_extraction"] is not None
        assert dual.calls == [list(dual.IDS)]  # both missing parts, one shared pass
        assert "loading_encoder" in stages and "completed" in stages
        caches = list_feature_caches(processed_dir, manifest.slide_id)
        assert sorted(c["feature_id"] for c in caches) == sorted(result["feature_cache_ids"])

        report = verify_inference_artifacts(
            processed_dir, manifest.slide_id, result["inference_id"], expected_patch_count=manifest.patch_count
        )
        assert report["ok"] is True, report["problems"]
        with h5py.File(inference_dir(processed_dir, manifest.slide_id, result["inference_id"]) / INFERENCE_ATTENTION) as f:
            gate = f["channel_gate_mean"]
            assert gate.shape == (manifest.patch_count, 2) and gate.dtype == np.float32
            assert json.loads(gate.attrs["branch_roles"]) == list(dual.ROLES)
            assert gate.attrs["note"] == "channel-gate summary, not importance; association only"
            assert np.array_equal(f["x_level0"][()], manifest.x_level0)

        again = dual.run()
        assert again["reused_existing_result"] is True and again["inference_id"] == result["inference_id"]
        assert dual.calls == [list(dual.IDS)]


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

    def test_v0_abmil_result_has_class_contribution(self, manifest, slide_path, processed_dir, tmp_path):
        """Tracer (09-06): the single-encoder path writes attention.h5 schema 1.1 and the verifier reads it back ok."""
        models = tmp_path / "models"
        save_synthetic(models, manifest)
        result = run_slide_inference(request_for(manifest, slide_path, processed_dir, models))
        assert result["has_class_contribution"] is True
        assert result["class_contribution_residual_max"] <= 1e-5
        assert result["attention_schema_version"] == "1.1"
        assert result["model_fusion"] is None
        assert set(result["class_logits"]) == set(result["class_names"])

        report = verify_inference_artifacts(
            processed_dir, manifest.slide_id, result["inference_id"], expected_patch_count=manifest.patch_count
        )
        assert report["ok"] is True, report["problems"]
        assert report["has_class_contribution"] is True and report["logits_match_result"] is True
        assert report["rows"] == manifest.patch_count and report["schema_version"] == "1.1"
        assert report["contribution_residual_max"] <= 1e-5

        with h5py.File(inference_dir(processed_dir, manifest.slide_id, result["inference_id"]) / INFERENCE_ATTENTION) as f:
            contribution = f["class_contribution"]
            assert contribution.shape == (manifest.patch_count, 2) and contribution.dtype == np.float32
            assert contribution.attrs["definition"] == "a_i*(W_c h_i + b_c); column sums equal the logits"
            assert contribution.attrs["logit_space"] == "raw (pre-temperature)"
            assert f["logits"].shape == (2,)
            assert f.attrs["schema_version"] == "1.1" and f.attrs["pipeline_version"] == INFERENCE_PIPELINE_VERSION
            assert json.loads(f.attrs["class_names"]) == result["class_names"]

    def test_single_encoder_result_backward_compatible(self, manifest, slide_path, processed_dir, tmp_path):
        models = tmp_path / "models"
        contract = save_synthetic(models, manifest)
        result = run_slide_inference(request_for(manifest, slide_path, processed_dir, models))
        assert result["encoder_ids"] == [result["encoder_id"]]
        assert result["feature_cache_ids"] == [result["feature_cache_id"]]
        assert result["bag_feature_key"] == result["feature_cache_id"]
        assert result["feature_cache_hits"] == [result["feature_cache_hit"]]
        assert result["feature_cache_hit"] == all(result["feature_cache_hits"])
        assert result["inference_id"] == compute_inference_id(
            result["feature_cache_id"], contract.model_id, contract.weights_sha256 or ""
        )
        assert result["model_fusion"] is None  # single-encoder ABMIL carries no fusion
        assert "calibrated" not in _keys_at_any_depth(result)
        again = run_slide_inference(request_for(manifest, slide_path, processed_dir, models))
        assert again["feature_cache_hits"] == [result["feature_cache_hit"]]  # stored result is reused as stored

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
