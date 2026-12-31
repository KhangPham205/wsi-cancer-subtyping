"""Offline transformers CLS loader (Phase 19 plan 19-04, PFM-01).

All tests are network-free: the tiny Dinov2 is randomly initialised from a
hand-written config, the offline builder is exercised on a tiny
``save_pretrained`` directory, and the weights CLI downloader is a seam tests
replace. Real weights are never required; an optional real-weights test skips
when absent.
"""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys

import pytest

torch = pytest.importorskip("torch", reason="torch is required for the encoder tests")
transformers = pytest.importorskip("transformers", reason="transformers 5.x is required for the Dinov2 loader")

from wsi_ai.features.encoder import EncoderUnavailableError
from wsi_ai.features.encoder_specs import ENCODER_SPECS

PHIKON_ID = "phikon_v2"


def _block_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def _refuse(*_args, **_kwargs):
        raise AssertionError("network access attempted during an offline loader test")

    monkeypatch.setattr(socket.socket, "connect", _refuse)
    monkeypatch.setattr(socket, "create_connection", _refuse)


def test_builder_refuses_without_installed_files(tmp_path, monkeypatch):
    from wsi_ai.features.hf_dinov2 import build_dinov2_backbone

    _block_network(monkeypatch)
    spec = ENCODER_SPECS[PHIKON_ID]
    missing_weights = tmp_path / PHIKON_ID / "model.safetensors"
    with pytest.raises(EncoderUnavailableError, match="not installed"):
        build_dinov2_backbone(spec, missing_weights)


def test_builder_refuses_on_checksum_mismatch(tmp_path, monkeypatch):
    from wsi_ai.features import encoder_specs as es
    from wsi_ai.features.hf_dinov2 import build_dinov2_backbone

    _block_network(monkeypatch)
    spec = ENCODER_SPECS[PHIKON_ID]
    enc_dir = tmp_path / PHIKON_ID
    enc_dir.mkdir(parents=True)
    (enc_dir / "model.safetensors").write_bytes(b"not the real weights")
    (enc_dir / "config.json").write_bytes(b"{}")
    with pytest.raises(EncoderUnavailableError, match="checksum"):
        build_dinov2_backbone(spec, enc_dir / "model.safetensors")
    assert es.verify_weights_file(spec, tmp_path) is None


def test_tiny_dinov2_cls_shape():
    from transformers import Dinov2Config, Dinov2Model

    tiny = Dinov2Model(
        Dinov2Config(
            hidden_size=32,
            num_hidden_layers=2,
            num_attention_heads=2,
            intermediate_size=64,
            patch_size=16,
            image_size=224,
        )
    ).eval()
    batch = torch.randn(3, 3, 224, 224)
    with torch.no_grad():
        out = tiny(pixel_values=batch).last_hidden_state[:, 0]
    assert tuple(out.shape) == (3, 32)
    assert torch.isfinite(out).all()


def test_offline_builder_on_tiny_save_pretrained(tmp_path, monkeypatch):
    import dataclasses

    from transformers import Dinov2Config, Dinov2Model

    from wsi_ai.features import encoder_specs as es
    from wsi_ai.features.hf_dinov2 import Dinov2CLSBackbone, build_dinov2_backbone

    _block_network(monkeypatch)
    from transformers import Dinov2Config as _Cfg
    from transformers import Dinov2Model as _Model

    tiny = _Model(
        _Cfg(
            hidden_size=32,
            num_hidden_layers=2,
            num_attention_heads=2,
            intermediate_size=64,
            patch_size=16,
            image_size=224,
        )
    ).eval()
    encoder_id = "tiny_dinov2_test"
    enc_dir = tmp_path / encoder_id
    tiny.save_pretrained(str(enc_dir))
    weights_file = enc_dir / "model.safetensors"
    config_file = enc_dir / "config.json"
    assert weights_file.is_file() and config_file.is_file()

    base = ENCODER_SPECS[PHIKON_ID]
    spec = dataclasses.replace(
        base,
        encoder_id=encoder_id,
        weights_sha256_prefix=es.file_sha256(weights_file),
        weights_size_bytes=weights_file.stat().st_size,
        aux_sha256=es.file_sha256(config_file),
        aux_size_bytes=config_file.stat().st_size,
        aux_url="https://example.invalid/config.json",
        license_requires_acceptance=False,
    )
    monkeypatch.setitem(ENCODER_SPECS, spec.encoder_id, spec)
    module = build_dinov2_backbone(spec, weights_file)
    assert isinstance(module, Dinov2CLSBackbone)
    batch = torch.randn(2, 3, 224, 224)
    with torch.no_grad():
        out = module(batch)
    assert tuple(out.shape) == (2, 32)
    assert torch.isfinite(out).all()
    assert not module.training


def test_unknown_pooling_rejected(tmp_path, monkeypatch):
    import dataclasses

    from wsi_ai.features.hf_dinov2 import build_dinov2_backbone

    _block_network(monkeypatch)
    spec = dataclasses.replace(ENCODER_SPECS[PHIKON_ID], pooling="gap")
    monkeypatch.setitem(ENCODER_SPECS, spec.encoder_id, spec)
    with pytest.raises(EncoderUnavailableError, match="pooling"):
        build_dinov2_backbone(spec, tmp_path / "model.safetensors")


# --------------------------------------------------------------------------- weights aux-file seam (no network)


def _synthetic_aux_spec(tmp_path, monkeypatch):
    import dataclasses

    from wsi_ai.features import encoder_specs as es

    weights_payload = b"synthetic phikon weights payload"
    aux_payload = b'{"tiny": true}'
    spec = dataclasses.replace(
        ENCODER_SPECS[PHIKON_ID],
        encoder_id="synthetic_phikon_aux",
        weights_sha256_prefix=__import__("hashlib").sha256(weights_payload).hexdigest(),
        weights_size_bytes=len(weights_payload),
        aux_sha256=__import__("hashlib").sha256(aux_payload).hexdigest(),
        aux_size_bytes=len(aux_payload),
        aux_url="https://example.invalid/config.json",
    )
    monkeypatch.setitem(ENCODER_SPECS, spec.encoder_id, spec)
    return spec, weights_payload, aux_payload


def test_weights_aux_refused_before_network_without_flag(tmp_path, monkeypatch, capsys):
    from wsi_ai.features import weights

    spec, _, _ = _synthetic_aux_spec(tmp_path, monkeypatch)
    calls: list[tuple[str, str, str]] = []

    def _refuse(url: str, dst: str, sha: str) -> None:
        calls.append((url, dst, sha))
        raise AssertionError("network access attempted during a licence-gated refusal")

    monkeypatch.setattr(weights, "_download_url_to_file", _refuse)
    code = weights.main(["download", "--encoder", spec.encoder_id, "--dest", str(tmp_path)])
    out = capsys.readouterr()
    assert code == 2
    assert calls == []
    assert "license_not_accepted" in out.err
    assert not any(tmp_path.iterdir())


def test_weights_aux_download_and_accept_bind_both_digests(tmp_path, monkeypatch, capsys):
    import hashlib

    from wsi_ai.features import encoder_specs as es
    from wsi_ai.features import weights

    spec, weights_payload, aux_payload = _synthetic_aux_spec(tmp_path, monkeypatch)

    def _fake_download(url: str, dst: str, sha: str) -> None:
        if url == spec.weights_url:
            assert sha == spec.weights_sha256_prefix
            with open(dst, "wb") as handle:
                handle.write(weights_payload)
        elif url == spec.aux_url:
            assert sha == spec.aux_sha256
            with open(dst, "wb") as handle:
                handle.write(aux_payload)
        else:
            raise AssertionError(f"unexpected url {url}")

    monkeypatch.setattr(weights, "_download_url_to_file", _fake_download)
    code = weights.main(
        ["download", "--encoder", spec.encoder_id, "--dest", str(tmp_path), "--accept-license", spec.license_id]
    )
    out = capsys.readouterr()
    assert code == 0, out.err
    assert es.verify_weights_file(spec, tmp_path) == hashlib.sha256(weights_payload).hexdigest()
    assert es.verify_aux_file(spec, tmp_path) == hashlib.sha256(aux_payload).hexdigest()
    record = json.loads(es.license_record_path(spec, tmp_path).read_text(encoding="utf-8"))
    assert record["weights_sha256"] == hashlib.sha256(weights_payload).hexdigest()
    assert record["aux_sha256"] == hashlib.sha256(aux_payload).hexdigest()
    info = es.encoder_availability(spec, tmp_path)
    assert info["available"] is True

    # Tampering the aux file alone revokes availability (acceptance bound to both digests).
    (tmp_path / spec.encoder_id / (spec.aux_filename or "config.json")).write_bytes(b"tampered")
    assert es.encoder_availability(spec, tmp_path)["available"] is False


# --------------------------------------------------------------------------- transformers-absent-from-API-process seam


def test_encoder_import_does_not_pull_transformers():
    code = (
        "import sys, wsi_ai.features.encoder;"
        "assert 'transformers' not in sys.modules, 'encoder imports transformers eagerly';"
        "print('OK')"
    )
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr
    assert "OK" in done.stdout


def test_hf_dinov2_forces_offline_mode():
    code = (
        "import os, sys; import wsi_ai.features.hf_dinov2;"
        "assert os.environ.get('HF_HUB_OFFLINE') == '1';"
        "assert os.environ.get('HF_HUB_DISABLE_TELEMETRY') == '1';"
        "print('OK')"
    )
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr[-2000:]
    assert "OK" in done.stdout


def test_no_network_marker():
    assert os.environ.get("WSI_ALLOW_NETWORK_IN_TESTS") is None


# --------------------------------------------------------------------------- optional real-weights smoke (skips when absent)


def test_real_phikon_weights_smoke_skips_when_absent():
    from wsi_ai.features.encoder_specs import encoder_availability, get_encoder_spec
    from wsi_ai.runtime.paths import PathConfigError, models_dir

    try:
        weights_dir = models_dir()
    except PathConfigError:
        pytest.skip("WSI_MODELS_DIR is not configured")
    spec = get_encoder_spec(PHIKON_ID)
    if not encoder_availability(spec, weights_dir)["available"]:
        pytest.skip("real phikon-v2 weights are not installed (licence-gated, git-ignored)")
