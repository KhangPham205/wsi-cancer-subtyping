"""Dual-path encoder specs (Phase 8 plan 08-04): pins, order, validation, licence gating, weights CLI.

Everything here is torch-free: the specs are metadata, and the weights CLI downloader is a seam that tests
replace, so no test touches the network or the real 114 MB weight files.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from dataclasses import replace

import pytest
from wsi_ai.features import encoder_specs as es
from wsi_ai.features.encoder_specs import (
    DEFAULT_ENCODER_ID,
    DUAL_PATH_PREPROCESSING,
    ENCODER_SPECS,
    IMAGENET_MEAN,
    IMAGENET_STD,
    PreprocessingConfig,
)

RESNET_ID = "resnet50_trunc_imagenet"
CONVNEXT_ID = "convnextv2_tiny_in22k_imagenet"
SWIN_ID = "swin_tiny_in22k_imagenet"
DUAL_IDS = (CONVNEXT_ID, SWIN_ID)
RESNET_FINGERPRINT = "527fffca099d25b1"
DUAL_FINGERPRINT = "9762f2843cec838d"


# --------------------------------------------------------------------------- spec registry (D-02..D-07)
def test_resnet_fingerprint_pinned():
    assert ENCODER_SPECS[RESNET_ID].preprocessing.fingerprint() == RESNET_FINGERPRINT


def test_resnet_preprocessing_dict_unchanged():
    assert ENCODER_SPECS[RESNET_ID].preprocessing.to_dict() == {
        "resize_to": None,
        "interpolation": "bilinear",
        "mean": list(IMAGENET_MEAN),
        "std": list(IMAGENET_STD),
        "color_space": "RGB",
        "value_scale": "divide_by_255",
    }
    assert set(ENCODER_SPECS[RESNET_ID].preprocessing.to_dict()) == {
        "color_space",
        "interpolation",
        "mean",
        "resize_to",
        "std",
        "value_scale",
    }


@pytest.mark.parametrize("encoder_id", DUAL_IDS)
def test_dual_encoders_share_pinned_fingerprint(encoder_id):
    assert ENCODER_SPECS[encoder_id].preprocessing.fingerprint() == DUAL_FINGERPRINT
    assert ENCODER_SPECS[encoder_id].preprocessing is DUAL_PATH_PREPROCESSING


def test_registry_order_default_first():
    assert list(ENCODER_SPECS) == [RESNET_ID, CONVNEXT_ID, SWIN_ID]
    assert DEFAULT_ENCODER_ID == RESNET_ID
    assert next(iter(ENCODER_SPECS)) == DEFAULT_ENCODER_ID


@pytest.mark.parametrize(
    ("encoder_id", "sha", "size", "license_id", "needs_acceptance", "pooling"),
    [
        (
            CONVNEXT_ID,
            "6652fd90fc9c23977659e58515778e16fbbcd43f0b01fc693089cebe6d64c2a9",
            114561694,
            "cc-by-nc-4.0",
            True,
            "gap_prelogits",
        ),
        (
            SWIN_ID,
            "ccf222293c0b68831517657388e1adbb58094d6cf7c65938abd37f7bf782aa1f",
            114286722,
            "mit",
            False,
            "gap",
        ),
    ],
)
def test_dual_spec_pins(encoder_id, sha, size, license_id, needs_acceptance, pooling):
    spec = ENCODER_SPECS[encoder_id]
    assert spec.weights_sha256_prefix == sha
    assert len(sha) == 64 and all(c in "0123456789abcdef" for c in sha)
    assert spec.weights_revision and spec.weights_revision in spec.weights_url
    assert spec.weights_size_bytes == size
    assert spec.embedding_dim == 768
    assert spec.library == "timm"
    assert spec.weights_filename.endswith(".safetensors")
    assert spec.library_model_name and spec.library_model_name in spec.weights_url
    assert spec.pooling in {"gap", "gap_prelogits"} and spec.pooling == pooling
    assert spec.license_id == license_id
    assert spec.license_requires_acceptance is needs_acceptance
    assert spec.license_url
    assert spec.encoder_version == "1.0.0"
    assert spec.category == "ImageNet-pretrained engineering baseline"
    assert spec.pretraining_domain == "natural_images"
    assert spec.architecture == f"timm {spec.library_model_name} frozen backbone + {spec.pooling} (768-d)"


def test_resnet_spec_gains_only_descriptive_fields():
    spec = ENCODER_SPECS[RESNET_ID]
    assert spec.library == "torchvision"
    assert spec.license_id == "bsd-3-clause"
    assert spec.license_requires_acceptance is False
    assert (spec.library_model_name, spec.weights_revision, spec.weights_size_bytes) == (None, None, None)
    assert (spec.license_url, spec.auto_precision, spec.pooling) == (None, None, "gap")


_BASE = {"mean": IMAGENET_MEAN, "std": IMAGENET_STD}


@pytest.mark.parametrize(
    "kwargs",
    [
        {"resize_to": 224, "interpolation": "bicubic", "resize_backend": "cuda"},
        {"resize_to": None, "interpolation": "bicubic", "resize_backend": "torch"},
        {"resize_to": 224, "interpolation": "lanczos", "resize_backend": "torch"},
        {"resize_to": 224, "interpolation": "bicubic", "antialias": True},
        {"resize_to": 224, "interpolation": "bicubic", "antialias": False, "resize_backend": "pil"},
    ],
)
def test_preprocessing_config_validation(kwargs):
    with pytest.raises(ValueError):
        PreprocessingConfig(**_BASE, **kwargs)


def test_preprocessing_config_valid_combinations():
    assert DUAL_PATH_PREPROCESSING.to_dict()["antialias"] is True
    assert DUAL_PATH_PREPROCESSING.to_dict()["resize_backend"] == "torch"
    assert ENCODER_SPECS[RESNET_ID].preprocessing.resize_backend is None
    PreprocessingConfig(**_BASE, resize_to=224, interpolation="bilinear", resize_backend="torch")
    PreprocessingConfig(**_BASE, resize_to=224, interpolation="bilinear", resize_backend="pil")
    PreprocessingConfig(**_BASE, resize_to=None, interpolation="bilinear", resize_backend="pil")


def test_no_contingency_specs_registered():
    assert len(ENCODER_SPECS) == 3
    assert not [k for k in ENCODER_SPECS if "nano" in k or "avg2x2" in k]


# --------------------------------------------------------------------------- licence-aware availability (D-14, D-15)

PAYLOAD = b"synthetic dual-path weights payload"
PAYLOAD_SHA = hashlib.sha256(PAYLOAD).hexdigest()
NC_ID = "synthetic_nc_encoder"
MIT_ID = "synthetic_mit_encoder"


@pytest.fixture
def nc_spec(monkeypatch):
    spec = replace(
        ENCODER_SPECS[CONVNEXT_ID],
        encoder_id=NC_ID,
        weights_sha256_prefix=PAYLOAD_SHA,
        weights_size_bytes=len(PAYLOAD),
    )
    monkeypatch.setitem(ENCODER_SPECS, NC_ID, spec)
    return spec


@pytest.fixture
def mit_spec(monkeypatch):
    spec = replace(
        ENCODER_SPECS[SWIN_ID],
        encoder_id=MIT_ID,
        weights_sha256_prefix=PAYLOAD_SHA,
        weights_size_bytes=len(PAYLOAD),
    )
    monkeypatch.setitem(ENCODER_SPECS, MIT_ID, spec)
    return spec


def _install(spec, weights_dir, payload=PAYLOAD):
    path = es.encoder_weights_path(spec, weights_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(payload)
    return path


def _write_replace(path, text):
    """Write like the weights CLI does (tmp + os.replace), so the record cache sees a new inode."""
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def _record(spec, weights_dir, sha, *, license_id=None):
    record = es.build_license_record(
        spec, sha, accepted_via="accept", accepted_at="2026-10-17T00:00:00+00:00"
    )
    if license_id is not None:
        record["license_id"] = license_id
    _write_replace(es.license_record_path(spec, weights_dir), json.dumps(record))


def test_verify_weights_file_checks_the_full_pin(nc_spec, tmp_path):
    assert es.verify_weights_file(nc_spec, tmp_path) is None  # absent
    _install(nc_spec, tmp_path)
    assert es.verify_weights_file(nc_spec, tmp_path) == PAYLOAD_SHA
    _install(nc_spec, tmp_path, b"another payload")
    assert es.verify_weights_file(nc_spec, tmp_path) is None


def test_tampered_weights_refused(nc_spec, tmp_path):
    _install(nc_spec, tmp_path, b"tampered bytes")
    info = es.encoder_availability(nc_spec, tmp_path)
    assert info["available"] is False
    assert "checksum" in info["reason"]
    assert info["license_accepted"] is None  # checksum precedes licence
    assert info["weights_sha256"] is None


def test_nc_weights_unavailable_without_acceptance_record(nc_spec, tmp_path):
    _install(nc_spec, tmp_path)
    info = es.encoder_availability(nc_spec, tmp_path)
    assert info["available"] is False
    assert info["license_accepted"] is False
    assert info["reason"] == (
        f"Licence cc-by-nc-4.0 has not been accepted. Run: python -m wsi_ai.features.weights accept "
        f"--encoder {NC_ID} --dest <weights_dir> --accept-license cc-by-nc-4.0"
    )


def test_acceptance_record_bound_to_sha(nc_spec, tmp_path):
    _install(nc_spec, tmp_path)
    _record(nc_spec, tmp_path, PAYLOAD_SHA)
    info = es.encoder_availability(nc_spec, tmp_path)
    assert info["available"] is True
    assert info["license_accepted"] is True
    assert info["weights_sha256"] == PAYLOAD_SHA
    assert info["reason"] is None
    # a record for a different file digest counts as no record
    _record(nc_spec, tmp_path, "0" * 64)
    info = es.encoder_availability(nc_spec, tmp_path)
    assert info["available"] is False and info["license_accepted"] is False
    # a record naming another licence counts as no record
    _record(nc_spec, tmp_path, PAYLOAD_SHA, license_id="mit")
    assert es.encoder_availability(nc_spec, tmp_path)["license_accepted"] is False
    # an unparseable record counts as absent
    _write_replace(es.license_record_path(nc_spec, tmp_path), "{not json")
    assert es.read_license_record(nc_spec, tmp_path) is None
    assert es.encoder_availability(nc_spec, tmp_path)["license_accepted"] is False


def test_license_record_has_exactly_the_d15_keys(nc_spec):
    record = es.build_license_record(nc_spec, PAYLOAD_SHA, accepted_via="download", accepted_at="2026-10-17T00:00:00Z")
    assert set(record) == {
        "schema",
        "encoder_id",
        "license_id",
        "license",
        "license_url",
        "weights_url",
        "weights_sha256",
        "accepted_at",
        "accepted_via",
    }
    assert record["schema"] == "license-acceptance/1.0" == es.LICENSE_RECORD_SCHEMA
    assert es.LICENSE_RECORD_FILENAME == "LICENSE_ACCEPTED.json"
    with pytest.raises(ValueError):
        es.build_license_record(nc_spec, PAYLOAD_SHA, accepted_via="api", accepted_at="x")


def test_unavailable_reason_contains_no_path(nc_spec, tmp_path):
    reasons = [es.encoder_availability(nc_spec, tmp_path)["reason"]]  # not installed
    _install(nc_spec, tmp_path, b"tampered bytes")
    reasons.append(es.encoder_availability(nc_spec, tmp_path)["reason"])  # checksum
    _install(nc_spec, tmp_path)
    reasons.append(es.encoder_availability(nc_spec, tmp_path)["reason"])  # licence
    assert all(reasons)
    for reason in reasons:
        assert str(tmp_path) not in reason
        assert tmp_path.name not in reason
        assert nc_spec.weights_filename not in reason
        assert "/tmp" not in reason


def test_mit_spec_needs_no_record(mit_spec, tmp_path):
    _install(mit_spec, tmp_path)
    info = es.encoder_availability(mit_spec, tmp_path)
    assert info["available"] is True
    assert info["license_accepted"] is None
    assert info["weights_sha256"] == PAYLOAD_SHA
    assert not es.license_record_path(mit_spec, tmp_path).exists()


def test_encoder_specs_and_weights_import_torch_free():
    code = (
        "import sys, wsi_ai.features.encoder_specs, wsi_ai.features.weights;"
        "bad = [m for m in ('torch', 'torchvision', 'timm') if m in sys.modules];"
        "assert not bad, bad"
    )
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr
