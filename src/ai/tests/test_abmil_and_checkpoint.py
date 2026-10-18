"""ABMIL model, checkpoint contract, safe loading, and the trusted registry."""

from __future__ import annotations

import json
import pickle

import pytest
import torch
from wsi_ai.models.abmil import ABMIL, ABMILConfig, EmptyBagError
from wsi_ai.models.checkpoint import (
    CHECKPOINT_JSON,
    PROVENANCE_SYNTHETIC,
    PROVENANCE_TRAINED,
    WEIGHTS_FILE,
    CheckpointContract,
    CheckpointError,
    check_feature_compatibility,
    check_patch_compatibility,
    load_checkpoint,
    read_contract,
    save_checkpoint,
    software_versions,
)
from wsi_ai.models.dual_path import DualPathABMIL, DualPathABMILConfig
from wsi_ai.models.model_registry import (
    MODEL_UNAVAILABLE_MESSAGE,
    ModelNotFoundError,
    ModelRegistry,
)

CFG = ABMILConfig(in_dim=32, num_classes=3, hidden_dim=16, attention_dim=8, dropout=0.25)
PATCH = {
    "resolution_mode": "native_level", "output_width": 256, "output_height": 256,
    "target_mpp_x": None, "target_mpp_y": None, "native_level": 0,
}
ENCODER = {
    "encoder_id": "test_tiny_cnn", "encoder_version": "0.0.1",
    "encoder_weights_sha256": "synthetic-test-weights", "preprocessing_fingerprint": "fp123",
}


def make_contract(model_id="synthetic_model", provenance=PROVENANCE_SYNTHETIC, **kw) -> CheckpointContract:
    base = dict(
        model_id=model_id,
        model_version="0.0.1",
        architecture="abmil",
        model_config=CFG.to_dict(),
        task={"task_id": "synthetic_task", "task_name": "Synthetic", "label_mapping": {"a": 0, "b": 1, "c": 2},
              "num_classes": 3, "prediction_unit": "slide"},
        embedding_dim=32,
        encoder=dict(ENCODER),
        patch_extraction=dict(PATCH),
        feature_algorithm={"name": "frozen_encoder_patch_features", "version": "1.0.0"},
        training={"note": "synthetic fixture"},
        software=software_versions(),
        provenance=provenance,
    )
    base.update(kw)
    return CheckpointContract(**base)


def feature_manifest(**identity_overrides) -> dict:
    ident = {**ENCODER, "feature_algorithm": "frozen_encoder_patch_features", "feature_algorithm_version": "1.0.0"}
    ident.update(identity_overrides)
    return {"identity": ident, "embedding_dim": 32, "source_patch_manifest": {"extraction_config": dict(PATCH)}}


# --------------------------------------------------------------------------- ABMIL
class TestABMIL:
    @pytest.mark.parametrize("n", [1, 7, 500])
    def test_variable_bag_sizes(self, n):
        model = ABMIL(CFG).eval()
        out = model(torch.randn(n, 32))
        assert out.logits.shape == (3,)
        assert out.attention.shape == (n,)
        assert torch.isclose(out.attention.sum(), torch.tensor(1.0))
        probs = torch.softmax(out.logits, 0)
        assert torch.all(probs >= 0) and torch.isclose(probs.sum(), torch.tensor(1.0))

    def test_empty_bag(self):
        with pytest.raises(EmptyBagError):
            ABMIL(CFG)(torch.zeros(0, 32))

    def test_wrong_dim(self):
        with pytest.raises(ValueError, match="in_dim"):
            ABMIL(CFG)(torch.randn(5, 16))

    def test_deterministic_in_eval(self):
        torch.manual_seed(0)
        model = ABMIL(CFG).eval()
        bag = torch.randn(50, 32)
        assert torch.equal(model(bag).logits, model(bag).logits)

    def test_chunked_equals_full(self):
        torch.manual_seed(1)
        model = ABMIL(CFG).eval()
        bag = torch.randn(1003, 32)
        full = model(bag)
        chunked = model(bag, instance_chunk_size=128)
        assert torch.allclose(full.logits, chunked.logits, atol=1e-5)
        assert torch.allclose(full.attention, chunked.attention, atol=1e-6)

    def test_chunked_refused_in_train_mode(self):
        with pytest.raises(RuntimeError):
            ABMIL(CFG).train()(torch.randn(10, 32), instance_chunk_size=4)

    def test_gradients_flow(self):
        model = ABMIL(CFG).train()
        out = model(torch.randn(20, 32))
        torch.nn.functional.cross_entropy(out.logits[None], torch.tensor([1])).backward()
        assert all(p.grad is not None for p in model.parameters())

    def test_ungated_variant(self):
        cfg = ABMILConfig(in_dim=32, num_classes=2, gated=False)
        assert ABMIL(cfg).eval()(torch.randn(4, 32)).logits.shape == (2,)

    def test_invalid_config(self):
        with pytest.raises(ValueError):
            ABMILConfig(in_dim=8, num_classes=1)

    def test_abmil_state_dict_keys_unchanged(self):
        """The instance-encoder hook must not rename V0 weights (registered checkpoints, Phase 16 binding)."""
        keys = set(ABMIL(CFG).state_dict())
        assert keys == {
            "instance_encoder.0.weight", "instance_encoder.0.bias",
            "attention_v.weight", "attention_v.bias",
            "attention_u.weight", "attention_u.bias",
            "attention_w.weight", "attention_w.bias",
            "classifier.weight", "classifier.bias",
        }


# --------------------------------------------------------------------------- checkpoint
class TestCheckpoint:
    def test_save_load_roundtrip(self, tmp_path):
        torch.manual_seed(0)
        model = ABMIL(CFG).eval()
        contract = save_checkpoint(tmp_path / "m", make_contract(), model)
        assert contract.weights_sha256 and contract.created_at
        loaded_contract, loaded = load_checkpoint(tmp_path / "m", allow_synthetic=True)
        bag = torch.randn(30, 32)
        assert torch.equal(model(bag).logits, loaded(bag).logits)
        assert loaded_contract.class_names == ["a", "b", "c"]
        assert not loaded.training

    def test_synthetic_checkpoint_refused_by_default(self, tmp_path):
        save_checkpoint(tmp_path / "m", make_contract(), ABMIL(CFG))
        with pytest.raises(CheckpointError, match="synthetic"):
            load_checkpoint(tmp_path / "m")

    def test_tampered_weights_rejected(self, tmp_path):
        save_checkpoint(tmp_path / "m", make_contract(), ABMIL(CFG))
        torch.save({"classifier.weight": torch.zeros(3, 16)}, str(tmp_path / "m" / WEIGHTS_FILE))
        with pytest.raises(CheckpointError, match="SHA-256"):
            load_checkpoint(tmp_path / "m", allow_synthetic=True)

    def test_arbitrary_pickled_objects_are_not_loaded(self, tmp_path):
        """Even with a matching checksum, weights_only loading refuses non-tensor objects."""
        save_checkpoint(tmp_path / "m", make_contract(), ABMIL(CFG))
        weights = tmp_path / "m" / WEIGHTS_FILE
        weights.write_bytes(pickle.dumps(Exploit(tmp_path / "pwned")))
        meta = json.loads((tmp_path / "m" / CHECKPOINT_JSON).read_text())
        import hashlib

        meta["weights_sha256"] = hashlib.sha256(weights.read_bytes()).hexdigest()
        (tmp_path / "m" / CHECKPOINT_JSON).write_text(json.dumps(meta))
        with pytest.raises(Exception) as info:
            load_checkpoint(tmp_path / "m", allow_synthetic=True)
        assert not isinstance(info.value, AssertionError)
        assert not (tmp_path / "pwned").exists()

    @pytest.mark.parametrize(
        "change",
        [
            {"task": {"task_id": "t", "task_name": "T", "label_mapping": {"a": 0, "b": 1}, "num_classes": 3}},
            {"embedding_dim": 64},
            {"architecture": "clam_sb"},
            {"encoder": {"encoder_id": "x"}},
            {"provenance": "unknown"},
        ],
    )
    def test_invalid_contracts(self, tmp_path, change):
        with pytest.raises(CheckpointError):
            save_checkpoint(tmp_path / "m", make_contract(**change), ABMIL(CFG))

    def test_weights_architecture_mismatch(self, tmp_path):
        save_checkpoint(tmp_path / "m", make_contract(), ABMIL(CFG))
        meta = json.loads((tmp_path / "m" / CHECKPOINT_JSON).read_text())
        meta["model_config"]["hidden_dim"] = 99
        (tmp_path / "m" / CHECKPOINT_JSON).write_text(json.dumps(meta))
        with pytest.raises(CheckpointError, match="architecture"):
            load_checkpoint(tmp_path / "m", allow_synthetic=True)


class Exploit:
    """A pickle that would run a shell command if unpickled unrestricted."""

    def __init__(self, marker):
        self.marker = marker

    def __reduce__(self):
        import os

        return (os.system, (f"touch '{self.marker}'",))


# --------------------------------------------------------------------------- compatibility
class TestCompatibility:
    def test_compatible(self):
        assert check_feature_compatibility(make_contract(), feature_manifest()) == []

    @pytest.mark.parametrize(
        "override",
        [{"encoder_id": "resnet50_trunc_imagenet"}, {"encoder_weights_sha256": "other"},
         {"preprocessing_fingerprint": "zzz"}, {"feature_algorithm_version": "2.0.0"}],
    )
    def test_incompatible_encoder_or_preprocessing(self, override):
        assert check_feature_compatibility(make_contract(), feature_manifest(**override))

    def test_wrong_embedding_dim(self):
        fm = feature_manifest()
        fm["embedding_dim"] = 1024
        assert any("embedding_dim" in p for p in check_feature_compatibility(make_contract(), fm))

    def test_patch_definition_mismatch(self):
        target = {**PATCH, "resolution_mode": "target_mpp", "target_mpp_x": 0.5, "target_mpp_y": 0.5, "native_level": None}
        contract = make_contract(patch_extraction=target)
        assert check_patch_compatibility(contract, target) == []
        assert check_patch_compatibility(contract, {**target, "target_mpp_x": 1.0})
        assert check_patch_compatibility(contract, PATCH)
        assert check_patch_compatibility(make_contract(), {**PATCH, "output_width": 224})


# --------------------------------------------------------------------------- registry
class TestRegistry:
    def test_empty_registry(self, tmp_path):
        reg = ModelRegistry(tmp_path / "models")
        assert reg.list_models() == []
        with pytest.raises(ModelNotFoundError, match=MODEL_UNAVAILABLE_MESSAGE):
            reg.load_contract("anything")

    def test_synthetic_models_hidden_unless_allowed(self, tmp_path):
        save_checkpoint(tmp_path / "synthetic_model", make_contract(), ABMIL(CFG))
        assert ModelRegistry(tmp_path).list_models() == []
        with pytest.raises(ModelNotFoundError):
            ModelRegistry(tmp_path).load("synthetic_model")
        allowed = ModelRegistry(tmp_path, allow_synthetic=True)
        assert [m.model_id for m in allowed.available_models()] == ["synthetic_model"]
        contract, model = allowed.load("synthetic_model")
        assert contract.is_synthetic

    def test_trained_model_listed_and_invalid_reported(self, tmp_path):
        save_checkpoint(tmp_path / "real_model", make_contract("real_model", PROVENANCE_TRAINED), ABMIL(CFG))
        broken = tmp_path / "broken_model"
        broken.mkdir()
        (broken / CHECKPOINT_JSON).write_text("{}")
        entries = {m.model_id: m for m in ModelRegistry(tmp_path).list_models()}
        assert entries["real_model"].status == "available"
        assert entries["real_model"].summary["class_names"] == ["a", "b", "c"]
        assert entries["broken_model"].status == "invalid"

    @pytest.mark.parametrize("bad_id", ["../outside", "/etc/passwd", "a/b", "", ".hidden"])
    def test_model_id_confined_to_registry(self, tmp_path, bad_id):
        with pytest.raises(ModelNotFoundError):
            ModelRegistry(tmp_path).resolve_dir(bad_id)

    def test_directory_name_must_match_model_id(self, tmp_path):
        save_checkpoint(tmp_path / "renamed", make_contract("original", PROVENANCE_TRAINED), ABMIL(CFG))
        entries = ModelRegistry(tmp_path).list_models()
        assert entries[0].status == "invalid"
        with pytest.raises(CheckpointError):
            ModelRegistry(tmp_path).load_contract("renamed")

    def test_read_contract_requires_file(self, tmp_path):
        with pytest.raises(CheckpointError):
            read_contract(tmp_path)


# --------------------------------------------------------------------------- dual-path contract (Phase 9, FUS-01)
DUAL_CFG = DualPathABMILConfig(
    in_dim=32, num_classes=3, hidden_dim=16, attention_dim=8, branch_dims=(16, 16), align_dim=8
)


def dual_encoder_entry(role: str, suffix: str) -> dict:
    return {
        "role": role,
        "encoder_id": f"enc_{suffix}",
        "encoder_version": "0.0.1",
        "encoder_weights_sha256": f"synthetic-weights-{suffix}",
        "preprocessing_fingerprint": f"fp-{suffix}",
        "embedding_dim": 16,
        "license": None,
    }


def make_dual_contract(**kw) -> CheckpointContract:
    """A V4 (concat + channel attention) dual-path contract: cnn then transformer, 16 + 16 = 32."""
    encoders = kw.pop("encoders", [dual_encoder_entry("cnn", "cnn"), dual_encoder_entry("transformer", "tr")])
    legacy = kw.pop(
        "encoder",
        {k: encoders[0][k] for k in ("encoder_id", "encoder_version", "encoder_weights_sha256",
                                       "preprocessing_fingerprint")},
    )
    base = {
        "architecture": "dual_path_abmil",
        "model_config": DUAL_CFG.to_dict(),
        "embedding_dim": 32,
        "encoders": encoders,
        "encoder": legacy,
        "format_version": "1.1",
    }
    base.update(kw)
    return make_contract(**base)


class TestDualPathContract:
    def test_dual_path_contract_validates(self):
        contract = make_dual_contract()
        assert contract.validate() == []
        summary = contract.summary()
        assert summary["fusion"] == "concat_channel_attention"
        assert summary["encoder_ids"] == ["enc_cnn", "enc_tr"]
        assert summary["architecture"] == "dual_path_abmil"

    def test_abmil_summary_fusion_is_none_and_keeps_existing_keys(self):
        summary = make_contract().summary()
        assert summary["fusion"] is None
        for key in ("model_id", "model_version", "format_version", "architecture", "task_id", "task_name",
                    "class_names", "num_classes", "embedding_dim", "encoder_id", "encoder_version",
                    "encoder_ids", "calibrated", "patch_extraction", "provenance", "selection_metric",
                    "created_at"):
            assert key in summary

    def test_dual_path_checkpoint_roundtrip_via_factory(self, tmp_path):
        torch.manual_seed(7)
        model = DualPathABMIL(DUAL_CFG).eval()
        save_checkpoint(tmp_path / "m", make_dual_contract(), model)
        contract, loaded = load_checkpoint(tmp_path / "m", allow_synthetic=True)
        assert isinstance(loaded, DualPathABMIL)
        assert [e["role"] for e in contract.encoders] == ["cnn", "transformer"]
        assert not loaded.training
        bag = torch.randn(25, 32)
        with torch.no_grad():
            assert torch.allclose(model(bag).logits, loaded(bag).logits, atol=1e-6)
