"""20D-D8 regression: the predictor never asks a full-bag (context MIL) model to chunk.

The demo's first real M1 prediction (19 462 patches, default ``instance_chunk_size`` 16 384) failed with
"ContextMIL requires a full bag; chunked evaluation is unsupported." The 20D-D5 synthetic fixture writes dummy weights
and never ran a real context-MIL forward through ``MILPredictor``. These tests build a small real ContextMIL (Mamba
mixer, reference scan, CPU) and score a bag larger than the chunk size. SYNTHETIC: random features, untrained weights.
"""

from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest
import torch

from wsi_ai.inference.predictor import MILPredictor
from wsi_ai.models.context_mil import BagTooLargeError
from wsi_ai.models.factory import build_model
from wsi_ai.runtime.device import ResolvedDevice

IN_DIM = 32


def _model(max_full_bag: int = 32768):
    torch.manual_seed(0)
    return build_model("context_mil", {
        "in_dim": IN_DIM, "num_classes": 2, "hidden_dim": 16, "attention_dim": 8, "dropout": 0.0,
        "mixer": "mamba", "mixer_config": {"direction": "bi", "positional_encoding": False, "scan_backend": "reference"},
        "max_full_bag": max_full_bag,
    }).eval()


def _predictor(model, chunk: int) -> MILPredictor:
    contract = SimpleNamespace(embedding_dim=IN_DIM, class_names=["LUAD", "LUSC"], calibration=None,
                               model_id="probe_full_bag", architecture="context_mil", requires_coords=True)
    device = ResolvedDevice(requested="cpu", device="cpu", name="cpu", total_memory_bytes=None)
    return MILPredictor(contract, model, device, instance_chunk_size=chunk)  # type: ignore[arg-type]


def _bag(n: int):
    rng = np.random.default_rng(0)
    side = int(np.ceil(np.sqrt(n)))
    coords = np.stack(np.meshgrid(np.arange(side), np.arange(side), indexing="ij"), -1).reshape(-1, 2)[:n]
    return rng.standard_normal((n, IN_DIM)).astype(np.float32), np.ascontiguousarray(coords, dtype=np.int64)


def test_context_mil_declares_full_bag():
    assert _model().requires_full_bag is True


def test_bag_larger_than_chunk_size_is_scored_in_one_pass():
    model = _model()
    emb, coords = _bag(300)
    pred = _predictor(model, chunk=64).predict(emb, coords=coords)
    with torch.no_grad():
        direct = model(torch.from_numpy(emb), coords=torch.from_numpy(coords)).logits.float()
    probs = torch.softmax(direct, dim=0).numpy()
    assert pred.predicted_class == ["LUAD", "LUSC"][int(probs.argmax())]


def test_full_bag_limit_still_enforced():
    emb, coords = _bag(300)
    with pytest.raises(BagTooLargeError):
        _predictor(_model(max_full_bag=256), chunk=64).predict(emb, coords=coords)
