"""Dual-path encoder specs (Phase 8 plan 08-04): pins, order, validation, licence gating, weights CLI.

Everything here is torch-free: the specs are metadata, and the weights CLI downloader is a seam that tests
replace, so no test touches the network or the real 114 MB weight files.
"""

from __future__ import annotations

import pytest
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
