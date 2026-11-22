"""The shared ``context_mil`` base (ADR-74) through the Phase 5 training seam, on SYNTHETIC feature caches.

Covers the 20B switch from ``context_mil_stub`` to ``context_mil`` + ``mamba`` (2026-11-19): the seam gives grid
coordinates exactly when the configured mixer needs them, and the saved checkpoint is a valid format-1.2 contract
whose runtime flags come from the trained model. Passing these tests is NOT evidence of classification performance.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import torch
from test_training_runner import EXT_A, TRAIN, VAL, build_world, make_ctx, selector

from wsi_ai.models.checkpoint import load_checkpoint
from wsi_ai.training.bag_dataset import FeatureBagDataset
from wsi_ai.training.runner import _resolve, architecture_requires_coords, run_training

MAMBA = {"hidden_dim": 8, "attention_dim": 4, "dropout": 0.25, "max_full_bag": 4096, "mixer": "mamba",
         "mixer_config": {"d_state": 4, "direction": "bi", "positional_encoding": False, "scan_backend": "reference"}}
IDENTITY = {"hidden_dim": 8, "attention_dim": 4, "dropout": 0.25, "max_full_bag": 4096, "mixer": "identity",
            "mixer_config": {}}


def _with_strides(processed: Path, ids: list[str]) -> None:
    """Sibling ``patch_manifest.json`` with a level-0 stride, so every synthetic cache resolves grid cells (19-08)."""
    for sid in ids:
        d = processed / sid / EXT_A
        d.mkdir(parents=True, exist_ok=True)
        (d / "patch_manifest.json").write_text(json.dumps({"stride": {"x": 256, "y": 256}}))


@pytest.mark.parametrize(("architecture", "config", "expected"), [
    ("abmil", {}, False),
    ("dual_path_abmil", {}, False),
    ("context_mil_stub", {"mixer": "mamba"}, True),
    ("context_mil", {}, False),                     # default mixer is identity
    ("context_mil", {"mixer": "identity"}, False),
    ("context_mil", {"mixer": "mamba"}, True),
])
def test_requires_coords_follows_the_context_mixer(architecture, config, expected):
    assert architecture_requires_coords(architecture, config) is expected


def test_context_mil_mamba_trains_through_the_seam_and_saves_a_12_contract(tmp_path):
    task, ds, processed, ids = build_world(tmp_path)
    _with_strides(processed, ids)
    ctx = make_ctx(task, ds, processed, [selector("enc_a")], architecture="context_mil", model_overrides=dict(MAMBA))
    out = run_training(ctx, train_ids=ids[TRAIN], val_ids=ids[VAL], eval_sets={"val": ids[VAL]},
                       out_dir=tmp_path / "run", model_id="ctx_mamba", log=lambda s: None)
    c = out.contract
    assert c.architecture == "context_mil" and c.format_version == "1.2"
    assert (c.requires_coords, c.coord_unit, c.ordering) == (True, "grid", "hilbert")
    assert c.supports_exact_contribution is True and c.permutation_invariant is True
    assert c.model_config["mixer"] == "mamba" and c.model_config["max_full_bag"] == 4096
    assert c.validate() == []
    assert out.metrics["val"]["n_samples"] == len(ids[VAL])

    loaded_contract, model = load_checkpoint(out.checkpoint_dir, allow_synthetic=True)
    assert loaded_contract.requires_coords is True
    bags, missing, _ = _resolve(ctx, ids[VAL][:1])
    assert not missing
    emb, coords, _, _ = FeatureBagDataset(bags, with_coords=True)[0]
    assert coords is not None
    with torch.no_grad():
        logits = model(emb, coords=coords).logits
    assert logits.shape == (task.num_classes,) and torch.isfinite(logits).all()


def test_context_mil_identity_stays_coordinate_free(tmp_path):
    task, ds, processed, ids = build_world(tmp_path)  # no strides: an identity model must not ask for grid cells
    ctx = make_ctx(task, ds, processed, [selector("enc_a")], architecture="context_mil", model_overrides=dict(IDENTITY))
    out = run_training(ctx, train_ids=ids[TRAIN], val_ids=ids[VAL], eval_sets={"val": ids[VAL]},
                       out_dir=tmp_path / "run", model_id="ctx_identity", log=lambda s: None)
    c = out.contract
    assert c.format_version == "1.2" and c.validate() == []
    assert (c.requires_coords, c.ordering, c.supports_exact_contribution, c.permutation_invariant) == (
        False, "identity", True, True)


def test_evaluation_takes_coordinates_from_the_model_not_the_context(tmp_path):
    """TV3 review (20A): evaluate_ids accepts any model; a Mamba model scored in an identity context still gets coords."""
    from wsi_ai.models.factory import build_model
    from wsi_ai.training.runner import evaluate_ids

    task, ds, processed, ids = build_world(tmp_path)
    _with_strides(processed, ids)
    ctx = make_ctx(task, ds, processed, [selector("enc_a")], architecture="context_mil", model_overrides=dict(IDENTITY))
    mamba = build_model("context_mil", {"in_dim": 16, "num_classes": 2, **MAMBA}).eval()
    metrics, preds = evaluate_ids(ctx, mamba, ids[VAL])
    assert metrics["n_samples"] == len(ids[VAL]) and len(preds) == len(ids[VAL])


def test_training_refuses_datasets_that_disagree_with_the_model(tmp_path, monkeypatch):
    from wsi_ai.training import runner

    task, ds, processed, ids = build_world(tmp_path)
    _with_strides(processed, ids)
    monkeypatch.setattr(runner, "architecture_requires_coords", lambda *a, **k: True)   # wrong for an identity mixer
    ctx = make_ctx(task, ds, processed, [selector("enc_a")], architecture="context_mil", model_overrides=dict(IDENTITY))
    with pytest.raises(ValueError, match="with_coords=True"):
        run_training(ctx, train_ids=ids[TRAIN], val_ids=ids[VAL], eval_sets={"val": ids[VAL]},
                     out_dir=tmp_path / "run", model_id="ctx_mismatch", log=lambda s: None)
