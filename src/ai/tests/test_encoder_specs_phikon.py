"""phikon_v2 encoder spec (Phase 19 plan 19-04, PFM-01): pins, licence gate, aux config pin.

Everything here is torch-free and network-free: the spec is metadata, the
weights CLI downloader is a seam tests replace, so no test touches the real
1.2 GB weight file or the network.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys

import pytest
from wsi_ai.features import encoder_specs as es
from wsi_ai.features import weights
from wsi_ai.features.encoder_specs import (
    DUAL_PATH_PREPROCESSING,
    ENCODER_SPECS,
)

PHIKON_ID = "phikon_v2"
RESNET_ID = "resnet50_trunc_imagenet"
CONVNEXT_ID = "convnextv2_tiny_in22k_imagenet"
SWIN_ID = "swin_tiny_in22k_imagenet"

PHIKON_REVISION = "2ae989a9c40cffaa27f0a6cb29cc94d1d6f9a5fd"
PHIKON_WEIGHTS_SHA = "261ae680fa699b3b951597fd57aa19c02ef735805acb104b93af69b36d928569"
PHIKON_CONFIG_SHA = "31b069a93e6b68741aba703e9b44b01c2e0d00a251023fde2af8e6fd80bc77fc"
PHIKON_WEIGHTS_SIZE = 1213455560
PHIKON_CONFIG_SIZE = 1214
PHIKON_LICENSE_ID = "owkin-phikon-v2-nc"

RESNET_FINGERPRINT = "527fffca099d25b1"
DUAL_FINGERPRINT = "9762f2843cec838d"


def test_phikon_registered_with_full_pins():
    spec = ENCODER_SPECS[PHIKON_ID]
    assert spec.encoder_version == "1.0.0"
    assert spec.pretraining_domain == "pathology"
    assert spec.embedding_dim == 1024
    assert "transformers" in spec.architecture
    assert "Dinov2" in spec.architecture or "dinov2" in spec.architecture.lower()
    assert "ViT-L/16" in spec.architecture
    assert "CLS" in spec.architecture
    assert spec.weights_filename == "model.safetensors"
    assert spec.weights_url == (
        "https://huggingface.co/owkin/phikon-v2/resolve/"
        f"{PHIKON_REVISION}/model.safetensors"
    )
    assert spec.weights_sha256_prefix == PHIKON_WEIGHTS_SHA
    assert len(spec.weights_sha256_prefix) == 64
    assert all(c in "0123456789abcdef" for c in spec.weights_sha256_prefix)
    assert PHIKON_REVISION in spec.weights_url
    assert spec.weights_revision == PHIKON_REVISION
    assert spec.weights_size_bytes == PHIKON_WEIGHTS_SIZE
    assert spec.library == "transformers"
    assert spec.library_model_name == "owkin/phikon-v2"
    assert spec.pooling == "cls"


def test_phikon_licence_gate_fields():
    spec = ENCODER_SPECS[PHIKON_ID]
    assert spec.license_id == PHIKON_LICENSE_ID
    assert spec.license_requires_acceptance is True
    assert spec.license_url == "https://huggingface.co/owkin/phikon-v2"
    assert "non-commercial" in spec.license.lower()


def test_phikon_aux_config_pin():
    spec = ENCODER_SPECS[PHIKON_ID]
    assert spec.aux_filename == "config.json"
    assert spec.aux_sha256 == PHIKON_CONFIG_SHA
    assert len(spec.aux_sha256 or "") == 64
    assert spec.aux_url == (
        "https://huggingface.co/owkin/phikon-v2/resolve/"
        f"{PHIKON_REVISION}/config.json"
    )
    assert spec.aux_size_bytes == PHIKON_CONFIG_SIZE
    assert PHIKON_REVISION in (spec.aux_url or "")


def test_phikon_preprocessing_matches_dual_path():
    spec = ENCODER_SPECS[PHIKON_ID]
    assert spec.preprocessing is DUAL_PATH_PREPROCESSING
    assert spec.preprocessing.fingerprint() == DUAL_FINGERPRINT


def test_existing_fingerprints_unchanged():
    assert ENCODER_SPECS[RESNET_ID].preprocessing.fingerprint() == RESNET_FINGERPRINT
    assert ENCODER_SPECS[CONVNEXT_ID].preprocessing.fingerprint() == DUAL_FINGERPRINT
    assert ENCODER_SPECS[SWIN_ID].preprocessing.fingerprint() == DUAL_FINGERPRINT


def test_aux_omitted_for_specs_without_aux():
    resnet_dict = ENCODER_SPECS[RESNET_ID].to_dict()
    assert "aux_filename" not in resnet_dict
    assert "aux_sha256" not in resnet_dict
    assert "aux_url" not in resnet_dict
    assert "aux_size_bytes" not in resnet_dict
    phikon_dict = ENCODER_SPECS[PHIKON_ID].to_dict()
    assert phikon_dict["aux_filename"] == "config.json"
    assert phikon_dict["aux_sha256"] == PHIKON_CONFIG_SHA
    assert phikon_dict["aux_url"].endswith("/config.json")
    assert phikon_dict["aux_size_bytes"] == PHIKON_CONFIG_SIZE


def test_phikon_registry_order_appends():
    ids = list(ENCODER_SPECS)
    assert ids[:3] == [RESNET_ID, CONVNEXT_ID, SWIN_ID]
    assert ids[3] == PHIKON_ID
    assert ENCODER_SPECS[PHIKON_ID].category == "Pathology foundation model"


# --------------------------------------------------------------------------- licence gate via the weights CLI seam (no network)

_NON_COMMERCIAL_SENTENCE = (
    "non-commercial use only; any checkpoint trained on these features inherits the restriction"
)


def _run(capsys, *argv):
    code = weights.main([str(a) for a in argv])
    out = capsys.readouterr()
    return code, out.out, out.err


def test_download_phikon_refused_without_accept_license(tmp_path, monkeypatch, capsys):
    calls: list[tuple[str, str, str]] = []

    def _refuse(url: str, dst: str, sha: str) -> None:
        calls.append((url, dst, sha))
        raise AssertionError("network access attempted during a licence-gated refusal")

    monkeypatch.setattr(weights, "_download_url_to_file", _refuse)
    code, _out, err = _run(capsys, "download", "--encoder", PHIKON_ID, "--dest", tmp_path)
    assert code == 2
    assert calls == []
    assert not any(tmp_path.iterdir())
    assert "license_not_accepted" in err
    spec = ENCODER_SPECS[PHIKON_ID]
    assert (spec.license_url or "") in err or (spec.source or "") in err
    assert _NON_COMMERCIAL_SENTENCE in err


def test_download_phikon_wrong_licence_refused_before_network(tmp_path, monkeypatch, capsys):
    def _refuse(url: str, dst: str, sha: str) -> None:
        raise AssertionError("network access attempted during a licence-gated refusal")

    monkeypatch.setattr(weights, "_download_url_to_file", _refuse)
    code, _out, err = _run(
        capsys, "download", "--encoder", PHIKON_ID, "--dest", tmp_path, "--accept-license", "mit"
    )
    assert code == 2
    assert "license_not_accepted" in err
    assert not any(tmp_path.iterdir())


def test_encoder_specs_and_weights_import_torch_free():
    code = (
        "import sys, wsi_ai.features.encoder_specs, wsi_ai.features.weights;"
        "bad = [m for m in ('torch', 'torchvision', 'timm', 'transformers') if m in sys.modules];"
        "assert not bad, bad"
    )
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr


def test_no_network_marker():
    # This module never opens a socket: the only downloader is the monkeypatched
    # seam above, and the spec pins are local metadata. The two refusal tests
    # assert zero downloader calls and an empty dest dir.
    assert os.environ.get("WSI_ALLOW_NETWORK_IN_TESTS") is None
