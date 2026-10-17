"""timm encoder loading (offline), device-side uint8 preprocessing and the real-weight guard tests.

The synthetic tests build a random-init ``convnextv2_atto`` and save it as a local safetensors file; they
verify software behaviour (strict offline load, shapes, no network), not embedding quality. The real-weight
tests are skip-guarded and are run by the 08-01 verification plan once the ConvNeXtV2 licence is accepted.
"""

from __future__ import annotations

import dataclasses
import importlib.util
import socket
from pathlib import Path

import pytest
import torch
from wsi_ai.features.encoder import (
    EncoderConfig,
    EncoderUnavailableError,
    load_encoder,
    preprocess_uint8_batch,
)
from wsi_ai.features.encoder_specs import (
    DUAL_PATH_PREPROCESSING,
    ENCODER_SPECS,
    EncoderSpec,
    file_sha256,
)

requires_timm = pytest.mark.skipif(
    importlib.util.find_spec("timm") is None,
    reason="timm not installed (pip install -e '../ai[ml,dev]')",
)

SYNTHETIC_ID = "synthetic_atto"
ATTO_DIM = 320


def _write_atto_weights(weights_dir: Path) -> Path:
    import timm
    from safetensors.torch import save_file

    torch.manual_seed(7)
    model = timm.create_model("convnextv2_atto", pretrained=False)
    out = weights_dir / SYNTHETIC_ID / "model.safetensors"
    out.parent.mkdir(parents=True)
    save_file({k: v.contiguous() for k, v in model.state_dict().items()}, str(out))
    return out


def _synthetic_spec(weights_file: Path, **overrides) -> EncoderSpec:
    base = dict(
        encoder_id=SYNTHETIC_ID,
        encoder_version="0.0.1",
        display_name="Synthetic ConvNeXtV2-atto",
        category="synthetic test fixture",
        pretraining_domain="none",
        architecture="timm convnextv2_atto random init",
        embedding_dim=ATTO_DIM,
        weights_filename="model.safetensors",
        weights_url=None,
        weights_sha256_prefix=file_sha256(weights_file),
        license="n/a (synthetic)",
        source="tests",
        preprocessing=DUAL_PATH_PREPROCESSING,
        library="timm",
        library_model_name="convnextv2_atto",
        license_id="synthetic",
        license_requires_acceptance=False,
        pooling="gap_prelogits",
    )
    base.update(overrides)
    return EncoderSpec(**base)


def _block_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def _refuse(*_args, **_kwargs):
        raise AssertionError("network access attempted during an offline encoder load")

    monkeypatch.setattr(socket.socket, "connect", _refuse)
    monkeypatch.setattr(socket, "create_connection", _refuse)


@requires_timm
def test_timm_offline_load_from_local_safetensors(tmp_path, monkeypatch):
    weights = _write_atto_weights(tmp_path)
    monkeypatch.setitem(ENCODER_SPECS, SYNTHETIC_ID, _synthetic_spec(weights))
    _block_network(monkeypatch)

    encoder = load_encoder(EncoderConfig(SYNTHETIC_ID, tmp_path), "cpu")

    generator = torch.Generator().manual_seed(1234)
    batch = torch.randint(0, 256, (2, 3, 256, 256), dtype=torch.uint8, generator=generator)
    pre = preprocess_uint8_batch(batch, encoder.preprocessing)
    assert pre.shape == (2, 3, 224, 224)
    out = encoder.encode_batch(pre)

    assert out.shape == (2, ATTO_DIM)
    assert torch.isfinite(out).all()
    assert encoder.weights_sha256 == file_sha256(weights)


@requires_timm
def test_unknown_pooling_rejected(tmp_path, monkeypatch):
    weights = _write_atto_weights(tmp_path)
    spec = dataclasses.replace(_synthetic_spec(weights), pooling="cls_token")
    monkeypatch.setitem(ENCODER_SPECS, SYNTHETIC_ID, spec)
    _block_network(monkeypatch)

    with pytest.raises(EncoderUnavailableError, match="pooling"):
        load_encoder(EncoderConfig(SYNTHETIC_ID, tmp_path), "cpu")
