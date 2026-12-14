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
from conftest import REAL_ENCODER_WEIGHTS_DIR, make_tiny_encoder, requires_real_encoder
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
        assert INFERENCE_PIPELINE_VERSION == "1.1.0" and stored["pipeline_version"] == "1.1.0"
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

    def save_single(self, model_id="synthetic_v0"):
        """A one-part V0 ABMIL checkpoint (contract 1.0) on the first synthetic encoder."""
        part = self.parts()[0]
        cfg = ABMILConfig(in_dim=part["embedding_dim"], num_classes=2)
        contract = CheckpointContract(
            model_id=model_id, model_version="0.0.0-synthetic", architecture="abmil",
            model_config=cfg.to_dict(), embedding_dim=part["embedding_dim"],
            task={"task_id": "synthetic_task", "task_name": "Synthetic plumbing test",
                  "label_mapping": {"synthetic_a": 0, "synthetic_b": 1}, "num_classes": 2,
                  "prediction_unit": "slide"},
            encoder={k: part[k] for k in (
                "encoder_id", "encoder_version", "encoder_weights_sha256", "preprocessing_fingerprint")},
            patch_extraction=patch_signature(self.manifest.extraction_config),
            feature_algorithm={"name": FEATURE_ALGORITHM, "version": FEATURE_ALGORITHM_VERSION},
            training={"note": "randomly initialized synthetic fixture; not trained"},
            software=software_versions(), provenance=PROVENANCE_SYNTHETIC,
        )
        torch.manual_seed(0)
        save_checkpoint(self.models / model_id, contract, ABMIL(cfg))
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

    def test_only_missing_parts_extracted(self, dual, manifest):
        dual.save()
        dual.precache(dual.IDS[0])
        first = dual.run()
        assert dual.calls == [[dual.IDS[1]]]  # one pass, only the missing part
        assert dual.syn.loaded == [dual.IDS[1]]
        assert first["feature_cache_hits"] == [True, False] and first["feature_cache_hit"] is False
        assert first["encoder_ids"] == list(dual.IDS)

        again = dual.run()
        assert again["reused_existing_result"] is True and again["inference_id"] == first["inference_id"]
        assert again["feature_cache_hits"] == [True, False]  # the stored result is reused as stored
        assert dual.calls == [[dual.IDS[1]]] and dual.syn.loaded == [dual.IDS[1]]

    def test_parts_from_different_extractions_rejected(self, dual, manifest, processed_dir):
        """T-09-16: caches of different extractions are refused (incompatible_model), never concatenated."""
        import copy

        from wsi_ai.features.feature_store import FeatureCacheEntry
        from wsi_ai.workers.analysis_worker import classify_error

        dual.save()
        dual.precache(*dual.IDS)
        real = pipeline.find_feature_cache

        def foreign_part_one(directory, identity, **kw):
            entry = real(directory, identity, **kw)
            if entry is None or identity.encoder_id != dual.IDS[1]:
                return entry
            tampered = copy.deepcopy(entry.manifest)
            tampered["identity"]["extraction_id"] = "ext_" + "0" * 16
            return FeatureCacheEntry(feature_id=entry.feature_id, directory=entry.directory, manifest=tampered)

        dual.monkeypatch.setattr(pipeline, "find_feature_cache", foreign_part_one)
        with pytest.raises(IncompatibleCheckpointError, match="extraction_id") as excinfo:
            dual.run()
        assert classify_error(excinfo.value)[0] == "incompatible_model"
        assert dual.calls == []
        assert not inference_dir(processed_dir, manifest.slide_id, "inf_" + "0" * 16).parent.exists()

    def test_parts_with_unequal_row_counts_rejected(self, dual, manifest, processed_dir):
        """T-09-16: the row counts of the loaded parts must equal the patch table before concatenation."""
        from wsi_ai.features.feature_store import FeatureCacheEntry

        class ShortEntry(FeatureCacheEntry):
            def load_embeddings(self):
                return super().load_embeddings()[:-1]

        dual.save()
        dual.precache(*dual.IDS)
        real = pipeline.find_feature_cache

        def short_part_one(directory, identity, **kw):
            entry = real(directory, identity, **kw)
            if entry is None or identity.encoder_id != dual.IDS[1]:
                return entry
            return ShortEntry(feature_id=entry.feature_id, directory=entry.directory, manifest=entry.manifest)

        dual.monkeypatch.setattr(pipeline, "find_feature_cache", short_part_one)
        with pytest.raises(IncompatibleCheckpointError, match="row count"):
            dual.run()
        assert not inference_dir(processed_dir, manifest.slide_id, "inf_" + "0" * 16).parent.exists()

    def test_dual_path_prediction_skips_single_part_check(self, dual, manifest):
        from wsi_ai.inference import predictor as predictor_module
        from wsi_ai.models import checkpoint as checkpoint_module

        contract = dual.save()
        forbidden: list[str] = []
        for owner, name in ((checkpoint_module, "check_feature_compatibility"), (MILPredictor, "validate_features")):
            dual.monkeypatch.setattr(owner, name, lambda *a, _n=name, **k: forbidden.append(_n))
        seen: list[list[dict]] = []
        real = predictor_module.check_features_compatibility

        def record(contract_arg, manifests):
            seen.append(list(manifests))
            return real(contract_arg, manifests)

        dual.monkeypatch.setattr(predictor_module, "check_features_compatibility", record)
        dual.run()
        assert forbidden == []
        assert len(seen) == 1 and len(seen[0]) == 2  # one call over all part manifests
        # part k is checked against encoders[k]: manifests arrive in contract order
        assert [m["identity"]["encoder_id"] for m in seen[0]] == [p["encoder_id"] for p in contract.encoders]
        assert [m["embedding_dim"] for m in seen[0]] == [p["embedding_dim"] for p in contract.encoders]

    def test_failing_part_is_named(self, dual, manifest):
        """T-09-17 / T-09-20: weights sha, availability and licence are checked per part before any load."""
        from wsi_ai.features.encoder_specs import encoder_weights_path

        parts = dual.parts()
        parts[1] = {**parts[1], "encoder_weights_sha256": "0" * 64}
        dual.save(parts=parts)
        with pytest.raises(IncompatibleCheckpointError, match=r"^part 1 \(transformer\): Installed encoder weights"):
            dual.run()

        dual.save()
        spec, _ = dual.syn.encoders[dual.IDS[1]]
        encoder_weights_path(spec, dual.syn.weights_dir).unlink()
        with pytest.raises(EncoderUnavailableError, match=r"^part 1 \(transformer\): "):
            dual.run()
        assert dual.calls == [] and dual.syn.loaded == []

    def test_multi_part_with_legacy_pil_spec_is_encoder_unavailable(
        self, monkeypatch, tmp_path, manifest, slide_path, processed_dir
    ):
        from wsi_ai.features.encoder import UnsupportedPreprocessingError
        from wsi_ai.features.feature_store import list_feature_caches
        from wsi_ai.workers.analysis_worker import classify_error

        pil = make_tiny_encoder(resize_to=64, resize_backend=None).spec.preprocessing
        env = DualEnv(monkeypatch, tmp_path, manifest, slide_path, processed_dir, syn_enc_b={"preprocessing": pil})
        env.save()
        with pytest.raises(UnsupportedPreprocessingError, match=r"part 1 \(transformer\)") as excinfo:
            env.run()
        assert isinstance(excinfo.value, EncoderUnavailableError)
        assert classify_error(excinfo.value)[0] == "encoder_unavailable"
        assert env.calls == [] and env.syn.loaded == []  # refused before any encoder load or patch read
        assert list_feature_caches(processed_dir, manifest.slide_id) == []

    def test_gate_dataset_only_for_channel_attention(self, dual, manifest, processed_dir):
        dual.save()
        dual.save(model_id="synthetic_concat", fusion="concat")
        gated = dual.run()
        plain = dual.run(model_id="synthetic_concat")
        assert plain["feature_cache_hits"] == [True, True]  # the caches are shared across models
        assert plain["model_fusion"] == "concat" and gated["model_fusion"] == "concat_channel_attention"
        with h5py.File(inference_dir(processed_dir, manifest.slide_id, gated["inference_id"]) / INFERENCE_ATTENTION) as f:
            assert "channel_gate_mean" in f
            assert json.loads(f["channel_gate_mean"].attrs["branch_roles"]) == list(dual.ROLES)
        with h5py.File(inference_dir(processed_dir, manifest.slide_id, plain["inference_id"]) / INFERENCE_ATTENTION) as f:
            assert "channel_gate_mean" not in f
            assert "class_contribution" in f and "logits" in f
        assert verify_inference_artifacts(
            processed_dir, manifest.slide_id, plain["inference_id"], expected_patch_count=manifest.patch_count
        )["ok"] is True

    def test_interrupted_write_leaves_no_partial_result(self, dual, manifest, processed_dir):
        """T-09-19: a write that dies midway leaves neither the result directory nor a temporary one."""
        dual.save()
        dual.precache(*dual.IDS)  # the failure must hit the result write, not the feature-cache writers
        listing = inference_dir(processed_dir, manifest.slide_id, "inf_" + "0" * 16).parent
        real = h5py.Group.create_dataset
        count = {"n": 0}

        def dies_on_third(self, *args, **kwargs):
            count["n"] += 1
            if count["n"] == 3:
                raise OSError("simulated write failure")
            return real(self, *args, **kwargs)

        with dual.monkeypatch.context() as patched:
            patched.setattr(h5py.Group, "create_dataset", dies_on_third)
            with pytest.raises(OSError, match="simulated write failure"):
                dual.run()
        assert count["n"] == 3 and dual.calls == []  # died on the third dataset of attention.h5
        assert not listing.exists() or list(listing.iterdir()) == []  # no inf_* dir, no .inf_*.tmp-* dir

        result = dual.run()  # the retry succeeds and publishes exactly one result
        assert [p.name for p in listing.iterdir()] == [result["inference_id"]]
        again = dual.run()
        assert again["reused_existing_result"] is True and again["inference_id"] == result["inference_id"]
        assert [p.name for p in listing.iterdir()] == [result["inference_id"]]

    def test_single_part_contract_uses_multi_part_path(self, dual, manifest):
        """Invariant: a one-part V0 contract runs the same per-part loop and keeps the one-part inference id."""
        from wsi_ai.features.feature_store import FeatureCacheIdentity

        contract = dual.save_single()
        dual.precache(dual.IDS[0])  # a cache hit, so only the pipeline's own per-part loop builds an identity
        builds: list[str] = []
        real = FeatureCacheIdentity.build

        def spy(*args, **kwargs):
            builds.append(kwargs["encoder_id"])
            return real(*args, **kwargs)

        dual.monkeypatch.setattr(FeatureCacheIdentity, "build", staticmethod(spy))
        result = dual.run(model_id="synthetic_v0")
        assert builds == [dual.IDS[0]]  # the per-part loop ran exactly once
        assert dual.calls == [] and result["feature_cache_hits"] == [True]
        assert result["encoder_ids"] == [dual.IDS[0]] and len(result["feature_cache_ids"]) == 1
        assert result["bag_feature_key"] == result["feature_cache_id"]
        assert result["inference_id"] == compute_inference_id(
            result["feature_cache_id"], contract.model_id, contract.weights_sha256 or ""
        )
        assert result["model_fusion"] is None and result["has_class_contribution"] is True
        with h5py.File(inference_dir(dual.processed_dir, manifest.slide_id, result["inference_id"]) / INFERENCE_ATTENTION) as f:
            assert "channel_gate_mean" not in f

    def test_single_part_cache_miss_keeps_extract_features(self, dual, manifest):
        """A one-part contract never takes the multi-encoder pass; its missing cache comes from extract_features."""
        dual.save_single()
        single_calls: list[str] = []
        real = pipeline.extract_features

        def spy(**kwargs):
            single_calls.append(kwargs["encoder"].encoder_id)
            return real(**kwargs)

        dual.monkeypatch.setattr(pipeline, "extract_features", spy)
        result = dual.run(model_id="synthetic_v0")
        assert single_calls == [dual.IDS[0]] and dual.calls == []
        assert result["feature_cache_hits"] == [False] and result["feature_cache_hit"] is False
        assert result["runtime"]["feature_extraction"] is not None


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


class TestContextMILStandin:
    """20D-D5: ``run_slide_inference`` for an M1-shaped stand-in.

    A tiny synthetic ``context_mil``/mamba checkpoint (format 1.2, ``requires_coords``,
    one synthetic part, recorded kernel → reference override) predicts end to end on a
    precached synthetic cache: coords come from the manifest stride, the override applies
    through the D4 registry path (a kernel scan would refuse on this host), and the
    written artifacts verify ok. Random weights, synthetic bag: plumbing only, no
    diagnostic meaning.
    """

    MODEL_ID = "synthetic_m1_standin"

    def _part(self, syn):
        spec, sha = syn.encoders["syn_enc_a"]
        return {
            "role": "primary",
            "encoder_id": "syn_enc_a",
            "encoder_version": spec.encoder_version,
            "encoder_weights_sha256": sha,
            "preprocessing_fingerprint": spec.preprocessing.fingerprint(),
            "embedding_dim": spec.embedding_dim,
            "license": None,
        }

    def _contract(self, manifest, part):
        from wsi_ai.models.context_mil import ContextMILConfig

        config = ContextMILConfig(
            in_dim=part["embedding_dim"], num_classes=2, hidden_dim=8, attention_dim=4, dropout=0.0,
            mixer="mamba",
            mixer_config={"direction": "bi", "positional_encoding": False, "scan_backend": "kernel"},
            max_full_bag=4096,
        )
        return CheckpointContract(
            model_id=self.MODEL_ID,
            model_version="0.0.0-synthetic",
            architecture="context_mil",
            model_config=config.to_dict(),
            embedding_dim=part["embedding_dim"],
            format_version="1.2",
            requires_coords=True,
            coord_unit="grid",
            ordering="hilbert",
            supports_exact_contribution=True,
            permutation_invariant=False,
            task={"task_id": "synthetic_task", "task_name": "Synthetic plumbing test",
                  "label_mapping": {"synthetic_a": 0, "synthetic_b": 1}, "num_classes": 2,
                  "prediction_unit": "slide"},
            encoder={k: part[k] for k in (
                "encoder_id", "encoder_version", "encoder_weights_sha256", "preprocessing_fingerprint")},
            encoders=[dict(part)],
            patch_extraction=patch_signature(manifest.extraction_config),
            feature_algorithm={"name": FEATURE_ALGORITHM, "version": FEATURE_ALGORITHM_VERSION},
            training={"note": "randomly initialized synthetic stand-in; not trained"},
            software=software_versions(),
            provenance=PROVENANCE_SYNTHETIC,
        )

    def _card(self, contract):
        from wsi_ai.models import model_card as model_card_module
        from wsi_ai.models.model_card import (
            DEPLOYMENT_EXPERIMENTAL,
            HELD_OUT_NOT_EVALUATED,
            HELD_OUT_NOT_EVALUATED_STATUS,
            SCOPE_STATEMENT_EN,
            validate_model_card,
        )

        card = {
            "schema": "model-card/1.1",
            "model": {
                "model_id": contract.model_id,
                "model_version": contract.model_version,
                "created_at": "2026-12-14T00:00:00Z",
                "weights_sha256": contract.weights_sha256,
                "weights_sha256_prefix": contract.weights_sha256[:12],
                "contract_sha256": "d" * 64,
                "variant": None,
                "architecture": contract.architecture,
                "architecture_description": model_card_module.describe_architecture(contract),
                "fusion": None,
            },
            "encoders": model_card_module._encoders_block(contract, v11=True),
            "task": {
                "task_id": "synthetic_task",
                "task_name": "Synthetic plumbing test",
                "class_names": contract.class_names,
                "class_display_names": None,
                "vi_status": "UNVERIFIED",
                "scope_statement": {"en": SCOPE_STATEMENT_EN, "vi": None},
            },
            "training_data": {"dataset": "synthetic"},
            "protocol": {
                "cv": {"note": "synthetic"},
                "refit": {"rule": "fixed_epochs", "weights": "final", "epochs": 2},
            },
            "cv_estimate": {"metric": "roc_auc", "mean": 0.84, "ci95": [0.76, 0.91],
                            "label": "model-selection estimate"},
            "metrics": {},
            "held_out_test": {
                "status": HELD_OUT_NOT_EVALUATED_STATUS,
                "text": HELD_OUT_NOT_EVALUATED,
                "test_access_count": 0,
            },
            "calibration": {"method": "temperature", "temperature": 1.3, "at_bound": False},
            "confidence_bands": None,
            "bias_checks": {},
            "shortcut_review": None,
            "honesty_level": "SYNTHETIC-TESTED",
            "honesty_note": "Synthetic M1 stand-in with random weights; its outputs carry no diagnostic meaning.",
            "limitations": ["Synthetic M1 stand-in; carries no diagnostic meaning."],
            "provenance": {"run_honesty_levels": {"cv": "SYNTHETIC-TESTED", "refit": "SYNTHETIC-TESTED"}},
            "ablation": None,
            "deployment": {"status": DEPLOYMENT_EXPERIMENTAL, "eval_protocol_sha256": "f" * 64},
            "inference_overrides": {"mixer_config.scan_backend": "reference"},
        }
        assert validate_model_card(card, contract=contract) == []
        return card

    def test_standin_pipeline_uses_coords_override_and_verifies(
        self, monkeypatch, tmp_path, manifest, slide_path, processed_dir
    ):
        import json as _json

        from wsi_ai.features.feature_store import FeatureCacheIdentity, find_feature_cache
        from wsi_ai.models.coords import MissingCoordinatesError, coords_for_cache
        from wsi_ai.models.factory import build_model

        syn = Synthetic(monkeypatch, tmp_path, ids=("syn_enc_a",))
        syn.precache("syn_enc_a", manifest, slide_path, processed_dir)
        part = self._part(syn)
        contract = self._contract(manifest, part)
        assert contract.validate() == []

        torch.manual_seed(0)
        models = tmp_path / "models"
        save_checkpoint(models / contract.model_id, contract,
                        build_model("context_mil", contract.model_config))
        (models / contract.model_id / "model_card.json").write_text(
            _json.dumps(self._card(contract), indent=1) + "\n", encoding="utf-8")

        registry = ModelRegistry(models, allow_synthetic=True)
        _, model = registry.load(self.MODEL_ID, device="cpu")
        assert model.mixer.forward_block.scan_backend == "reference"
        assert model.mixer.backward_block.scan_backend == "reference"

        identity = FeatureCacheIdentity.build(
            manifest,
            encoder_id=part["encoder_id"],
            encoder_version=part["encoder_version"],
            encoder_weights_sha256=part["encoder_weights_sha256"],
            preprocessing_fingerprint=part["preprocessing_fingerprint"],
        )
        entry = find_feature_cache(
            processed_dir, identity,
            expected_patch_count=manifest.patch_count, expected_dim=part["embedding_dim"],
        )
        assert entry is not None
        coords = coords_for_cache(entry)
        assert coords.shape == (manifest.patch_count, 2) and str(coords.dtype) == "int64"

        n = manifest.patch_count
        bag = np.random.default_rng(20_05).standard_normal((n, part["embedding_dim"])).astype(np.float32)
        predictor = MILPredictor.from_registry(registry, self.MODEL_ID, "cpu")
        with pytest.raises(MissingCoordinatesError):
            predictor.predict(bag)
        prediction = predictor.predict(bag, coords=coords)
        assert prediction.scan_backend == "reference"
        assert predictor.model.mixer.last_backend == "reference"
        assert prediction.contribution_residual_max() is not None
        assert prediction.contribution_residual_max() < 1e-3

        result = run_slide_inference(SlideInferenceRequest(
            slide_id=manifest.slide_id, slide_path=slide_path, extraction_dir=manifest.directory,
            model_id=self.MODEL_ID, processed_dir=processed_dir, models_dir=models,
            encoder_weights_dir=syn.weights_dir, extraction=CPU, allow_synthetic_models=True,
        ))
        assert result["status"] == "completed"
        assert result["model_architecture"] == "context_mil"
        assert result["patch_count"] == manifest.patch_count
        assert result["has_class_contribution"] is True
        assert result["class_contribution_residual_max"] < 1e-3
        assert result["attention_schema_version"] == "1.1"

        report = verify_inference_artifacts(
            processed_dir, manifest.slide_id, result["inference_id"], expected_patch_count=manifest.patch_count
        )
        assert report["ok"] is True, report["problems"]
        assert report["has_class_contribution"] is True and report["rows"] == manifest.patch_count
        assert report["contribution_residual_max"] < 1e-3

        with h5py.File(inference_dir(processed_dir, manifest.slide_id, result["inference_id"]) / INFERENCE_ATTENTION) as f:
            assert f["attention"][()].sum() == pytest.approx(1.0, abs=1e-5)
            assert f.attrs["schema_version"] == "1.1"


# --------------------------------------------------------------------------- #
# Phase 16 (16-06): batch_predict scores a checkpoint through the app prediction path
# --------------------------------------------------------------------------- #
def _heldout_dataset(slide_ids):
    """A synthetic labelled dataset over ``slide_ids`` (plumbing only, no real labels)."""
    from wsi_ai.tasks.labels import LabeledDataset, LabeledSample
    from wsi_ai.tasks.task_config import TaskConfig

    task = TaskConfig(task_id="synthetic_task", task_name="Synthetic plumbing test",
                      label_mapping={"synthetic_a": 0, "synthetic_b": 1})
    samples = [
        LabeledSample(slide_id=sid, slide_ref=f"synthetic/s{i}.tif", class_label=task.class_names[i % 2],
                      label_index=i % 2, patient_id=f"P{i}", split="test")
        for i, sid in enumerate(slide_ids)
    ]
    return LabeledDataset(task=task, samples=samples, source_name="synthetic", sha256="0" * 64)


def _result_logits(result: dict, class_names: list[str]) -> np.ndarray:
    """``result.json.class_logits`` is a dict by class name; the vector is in ``class_names`` order (RESEARCH C16)."""
    return np.asarray([result["class_logits"][name] for name in class_names], dtype=np.float64)


class TestBatchPredict:
    """D-11, D-12: one torch function scores any member on a slide list through the app predictor."""

    def _compare(self, dual, manifest, model_id):
        from wsi_ai.inference.batch_predict import predict_member

        result = dual.run(model_id=model_id)
        contract = dual.models / model_id
        [member] = predict_member(
            contract, [manifest.slide_id], processed_dir=dual.processed_dir,
            dataset=_heldout_dataset([manifest.slide_id]), extractions={manifest.slide_id: manifest.extraction_id},
            device="cpu", allow_synthetic=True,
        )
        names = result["class_names"]
        assert sorted(result["class_logits"]) == sorted(names)
        assert np.max(np.abs(member.logits.astype(np.float64) - _result_logits(result, names))) <= 1e-5
        with h5py.File(inference_dir(dual.processed_dir, manifest.slide_id, result["inference_id"])
                       / INFERENCE_ATTENTION) as f:
            stored = f["attention"][()]
        assert member.attention.dtype == np.float32 and member.attention.shape == stored.shape
        assert stored.shape == (manifest.patch_count,) and manifest.patch_count > 1
        assert np.allclose(member.attention, stored, atol=1e-6, rtol=0)
        assert member.slide_id == manifest.slide_id and member.patch_count == manifest.patch_count
        assert member.bag_feature_key == result["bag_feature_key"]
        assert member.extraction_id == manifest.extraction_id
        return member

    @pytest.mark.parametrize("shape", ["v0", "v4"])
    def test_batch_predict_matches_run_slide_inference(self, dual, manifest, shape):
        """Tracer (16-06): V0-shaped and dual-path V4-shaped checkpoints equal the app's stored result."""
        if shape == "v0":
            dual.save_single()
            model_id = "synthetic_v0"
        else:
            dual.save()
            model_id = "synthetic_dual"
        member = self._compare(dual, manifest, model_id)
        assert (member.channel_gate_mean is None) == (shape == "v0")

    @pytest.mark.parametrize(("model_id", "fusion", "gate"), [
        ("synthetic_v0", None, False), ("synthetic_concat", "concat", False),
        ("synthetic_dual", "concat_channel_attention", True),
    ])
    def test_batch_predict_dual_path_gate_only_for_channel_attention(self, dual, manifest, model_id, fusion, gate):
        from wsi_ai.inference.batch_predict import predict_member

        if fusion is None:
            dual.save_single(model_id)
        else:
            dual.save(model_id, fusion=fusion)
        dual.precache(*dual.IDS)
        [member] = predict_member(
            dual.models / model_id, [manifest.slide_id], processed_dir=dual.processed_dir,
            dataset=_heldout_dataset([manifest.slide_id]), extractions={manifest.slide_id: manifest.extraction_id},
            device="cpu", allow_synthetic=True,
        )
        if gate:
            assert member.channel_gate_mean.shape == (manifest.patch_count, 2)
            assert member.channel_gate_mean.dtype == np.float32
        else:
            assert member.channel_gate_mean is None
        assert member.attention.shape == (manifest.patch_count,)

    def test_batch_predict_missing_or_misaligned_part_reason_codes(self, tmp_path, monkeypatch):
        from test_multipart_bags import EXT_A, EXT_B, FP_B, make_dataset, write_cache

        from wsi_ai.inference import batch_predict
        from wsi_ai.inference.batch_predict import BagResolutionError, predict_member

        checkpoint = _syn_member_checkpoint(tmp_path, dims=(16, 8))
        loads: list[object] = []
        monkeypatch.setattr(batch_predict, "load_checkpoint", lambda *a, **k: loads.append(a))

        def scenario(name, parts_of_second, pins=None):
            """Two slides; slide 0 is always complete, slide 1 gets ``parts_of_second`` (a list of write_cache kwargs)."""
            root = tmp_path / name
            root.mkdir()
            dataset, ids = make_dataset(root, ["synthetic/s0.tif", "synthetic/s1.tif"])
            for sid, parts in ((ids[0], [{}, {}]), (ids[1], parts_of_second)):
                for (enc, dim), extra in zip((("enc_a", 16), ("enc_b", 8)), parts, strict=False):
                    write_cache(root / "processed", sid, encoder_id=enc, dim=dim, n=20, **extra)
            extractions = {sid: EXT_A for sid in ids} if pins is None else pins(ids)
            return {"processed_dir": root / "processed", "dataset": dataset, "extractions": extractions}, ids

        def refused(kwargs, ids, reason):
            with pytest.raises(BagResolutionError) as excinfo:
                predict_member(checkpoint, ids, device="cpu", allow_synthetic=True, **kwargs)
            assert excinfo.value.reason_code == reason
            assert excinfo.value.slide_ids == (ids[1],)  # only the broken slide is named, and none is skipped
            assert loads == []  # nothing was scored and no weight was loaded for any slide

        kwargs, ids = scenario("missing", [{}])  # slide 1 has no enc_b cache
        refused(kwargs, ids, "missing_test_features")
        kwargs, ids = scenario("other_extraction", [{"extraction_id": EXT_B}, {"extraction_id": EXT_B}])
        refused(kwargs, ids, "misaligned_features")  # present, but not the pinned extraction
        kwargs, ids = scenario("sibling_extraction", [{}, {"extraction_id": EXT_B}])
        refused(kwargs, ids, "misaligned_features")  # parts of different extractions
        kwargs, ids = scenario("sibling_manifest", [{}, {"fingerprint": FP_B}])
        refused(kwargs, ids, "misaligned_features")  # same extraction id, different patch table
        kwargs, ids = scenario("unpinned", [{}, {}], pins=lambda ids: {ids[0]: EXT_A})
        refused(kwargs, ids, "misaligned_features")  # a slide without a pin is never scored
        kwargs, ids = scenario("corrupt", [{}, {}])
        from wsi_ai.features.feature_store import FEATURES_H5, list_feature_caches

        part_b = next(m for m in list_feature_caches(kwargs["processed_dir"], ids[1])
                      if m["identity"]["encoder_id"] == "enc_b")
        (features_root(kwargs["processed_dir"], ids[1]) / part_b["feature_id"] / FEATURES_H5).unlink()
        refused(kwargs, ids, "missing_test_features")  # an unreadable cache is a missing part, not a skipped slide
        kwargs, ids = scenario("incompatible", [{}, {}])
        monkeypatch.setattr(batch_predict, "check_features_compatibility", lambda contract, manifests: ["problem"])
        with pytest.raises(BagResolutionError) as excinfo:
            predict_member(checkpoint, ids, device="cpu", allow_synthetic=True, **kwargs)
        assert excinfo.value.reason_code == "misaligned_features" and loads == []

    def test_batch_predict_full_bag_no_subsampling(self, tmp_path):
        from test_multipart_bags import EXT_A, make_dataset, write_cache

        from wsi_ai.inference.batch_predict import predict_member

        checkpoint = _syn_member_checkpoint(tmp_path, dims=(8,))
        dataset, (sid,) = make_dataset(tmp_path, ["synthetic/big.tif"])
        write_cache(tmp_path / "processed", sid, encoder_id="enc_a", dim=8, n=3000)
        [member] = predict_member(
            checkpoint, [sid], processed_dir=tmp_path / "processed", dataset=dataset, extractions={sid: EXT_A},
            device="cpu", instance_chunk_size=512, allow_synthetic=True,
        )
        assert member.attention.shape == (3000,) and member.patch_count == 3000
        assert float(member.attention.sum()) == pytest.approx(1.0, abs=1e-4)
        [no_attention] = predict_member(
            checkpoint, [sid], processed_dir=tmp_path / "processed", dataset=dataset, extractions={sid: EXT_A},
            device="cpu", return_attention=False, allow_synthetic=True,
        )
        assert no_attention.attention is None and no_attention.patch_count == 3000
        assert np.allclose(no_attention.logits, member.logits, atol=1e-5)  # chunk size never changes the logits

    def test_batch_predict_refuses_auto_device(self, tmp_path):
        from wsi_ai.inference.batch_predict import _checked_device, predict_member
        from wsi_ai.runtime.device import ResolvedDevice

        for bad in ("auto", "cuda", "cuda:0", "gpu"):
            with pytest.raises(ValueError, match="device"):  # raised before the (absent) checkpoint is opened
                predict_member(tmp_path / "no_such_checkpoint", ["slide_x"], processed_dir=tmp_path,
                               dataset=_heldout_dataset(["slide_x"]), extractions={}, device=bad)
        auto = ResolvedDevice(requested="auto", device="cpu", name="cpu", total_memory_bytes=None)
        with pytest.raises(ValueError, match="auto"):
            _checked_device(auto)
        with pytest.raises(ValueError, match="device"):
            _checked_device(None)
        assert _checked_device("cpu").device == "cpu"
        cuda = ResolvedDevice(requested="cuda", device="cuda:0", name="x", total_memory_bytes=1)
        assert _checked_device(cuda) is cuda  # an already-resolved CUDA device from a gpu_session holder is accepted

    def test_batch_predict_torch_threads(self):
        from wsi_ai.inference.batch_predict import torch_threads

        assert torch_threads() == torch.get_num_threads() >= 1


def _syn_member_checkpoint(tmp_path, dims):
    """A registered-looking synthetic checkpoint over ``enc_a`` (and ``enc_b``) with the test_multipart_bags identities."""
    from test_multipart_bags import _contract, _encoder_entry

    ids, roles = ("enc_a", "enc_b"), ("cnn", "transformer")
    entries = [_encoder_entry(role, enc, dim) for role, enc, dim in zip(roles, ids, dims, strict=False)]
    contract = _contract(entries)
    torch.manual_seed(0)
    if len(dims) == 1:
        model = ABMIL(ABMILConfig(in_dim=dims[0], num_classes=2))
    else:
        cfg = DualPathABMILConfig(in_dim=sum(dims), num_classes=2, hidden_dim=16, attention_dim=8,
                                  branch_roles=roles, branch_dims=tuple(dims), align_dim=8,
                                  fusion="concat_channel_attention")
        contract.architecture, contract.model_config = "dual_path_abmil", cfg.to_dict()
        model = DualPathABMIL(cfg)
    directory = tmp_path / "member"
    save_checkpoint(directory, contract, model)
    return directory
