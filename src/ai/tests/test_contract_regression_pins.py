"""Regression pins for the Phase 3 identities (CTR-03, D-26).

Every literal below was measured on 2026-09-29 from the Phase 3 code and the
CMU-1 smoke run. They exist so that no later change can silently re-key a
feature cache, a preprocessing fingerprint or an inference result: a re-key
would orphan the user's cached features and stored predictions.

Never edit a literal except in the commit that deliberately bumps the matching
version. Phase 9 updated the inference-id literal in its single, deliberate
pipeline-version bump (09-02); nothing else may touch these values.

These tests are SYNTHETIC-safe: the literal-identity pins need no slide, no
GPU and no torch. Only ``test_cmu1_feature_id_real_cache`` reads real data,
and it skips with a reason when the CMU-1 cache is not on this host.
"""

from __future__ import annotations

import json
from dataclasses import fields
from pathlib import Path

import pytest
from wsi_ai.features.encoder_specs import ENCODER_SPECS
from wsi_ai.features.feature_store import (
    FEATURE_ALGORITHM_VERSION,
    FeatureCacheIdentity,
)
from wsi_ai.inference.results import INFERENCE_PIPELINE_VERSION, bag_feature_key, compute_inference_id

RESNET_ID = "resnet50_trunc_imagenet"
RESNET_FINGERPRINT = "527fffca099d25b1"

CMU1_SLIDE_ID = "slide_f1b85e66658ec8c9"
CMU1_EXTRACTION_ID = "ext_8517d0cebf0b6e74"
CMU1_FEATURE_ID = "feat_4f087f39734f8c14"
# Phase 9 bumped INFERENCE_PIPELINE_VERSION 1.0.0 -> 1.1.0 once (09-02, D-17); the id of the same inputs changed.
CMU1_INFERENCE_ID_V1_0_0 = "inf_ec4db68eb1718257"  # history: the id under pipeline 1.0.0, kept for documentation
CMU1_INFERENCE_ID = "inf_0709addf0dadecc1"

# The literal CMU-1 identity (05-CONTEXT D-26). Do not "fix" any value here.
CMU1_IDENTITY = {
    "slide_id": CMU1_SLIDE_ID,
    "slide_version": "177552579:1758733540000000000:748773",
    "extraction_id": CMU1_EXTRACTION_ID,
    "manifest_fingerprint": "a66ef456f166426b869a14c942ed0ab4f5ed415b3efa661bd73c9668b3fb33da",
    "encoder_id": RESNET_ID,
    "encoder_version": "1.0.0",
    "encoder_weights_sha256": "0676ba61b6795bbe1773cffd859882e5e297624d384b6993f7c9e683e722fb8a",
    "preprocessing_fingerprint": RESNET_FINGERPRINT,
    "feature_algorithm": "frozen_encoder_patch_features",
    "feature_algorithm_version": "1.0.0",
}

# Field names of FeatureCacheIdentity: adding, renaming or reordering one changes
# every feature_id, so this tuple is pinned strictly.
FEATURE_CACHE_IDENTITY_FIELDS = (
    "slide_id",
    "slide_version",
    "extraction_id",
    "manifest_fingerprint",
    "encoder_id",
    "encoder_version",
    "encoder_weights_sha256",
    "preprocessing_fingerprint",
    "feature_algorithm",
    "feature_algorithm_version",
)

# Field names of PreprocessingConfig as of Phase 5.
# Phase 8 D-07 extends this deliberately (omit-when-None rule); update the constant in that
# commit. The resnet fingerprint pin below is what guards existing identities: a new field
# that is omitted from to_dict() while None leaves the fingerprint unchanged.
PREPROCESSING_CONFIG_FIELDS_PHASE5 = (
    "resize_to",
    "interpolation",
    "mean",
    "std",
    "color_space",
    "value_scale",
)


def test_resnet_preprocessing_fingerprint_pinned():
    preprocessing = ENCODER_SPECS[RESNET_ID].preprocessing
    assert preprocessing.fingerprint() == RESNET_FINGERPRINT
    # The fingerprint hashes to_dict(); pin its key set so a field added to
    # PreprocessingConfig without an omit-when-None rule is caught here, not in a cache miss.
    assert tuple(preprocessing.to_dict()) == PREPROCESSING_CONFIG_FIELDS_PHASE5


def test_cmu1_feature_id_from_literal_identity():
    assert FeatureCacheIdentity(**CMU1_IDENTITY).feature_id() == CMU1_FEATURE_ID


def test_cmu1_feature_id_real_cache(monkeypatch):
    from wsi_ai.runtime.paths import PathConfigError, processed_dir

    # The autouse ``_isolate_wsi_env`` points WSI_PROCESSED_DIR at an empty tmp dir (R-40).
    # This pin exists to prove the repository's real CMU-1 cache, so it opts back out of
    # the isolation for this one read-only lookup.
    monkeypatch.delenv("WSI_PROCESSED_DIR", raising=False)
    try:
        processed = processed_dir()
    except PathConfigError as exc:
        pytest.skip(f"processed directory is not configured: {exc}")
    slide_dir = processed / CMU1_SLIDE_ID
    manifest_path = slide_dir / "features" / CMU1_FEATURE_ID / "feature_manifest.json"
    if not manifest_path.is_file():
        pytest.skip(
            f"CMU-1 feature cache not present on this host ({manifest_path}); "
            "re-run on the reference host with data/processed populated"
        )

    manifest = json.loads(manifest_path.read_text())
    identity = manifest["identity"]
    assert FeatureCacheIdentity(**identity).feature_id() == CMU1_FEATURE_ID

    from wsi_ai.imaging.patch_manifest import load_patch_manifest

    patch_manifest = load_patch_manifest(Path(slide_dir) / CMU1_EXTRACTION_ID)
    rebuilt = FeatureCacheIdentity.build(
        patch_manifest,
        encoder_id=identity["encoder_id"],
        encoder_version=identity["encoder_version"],
        encoder_weights_sha256=identity["encoder_weights_sha256"],
        preprocessing_fingerprint=identity["preprocessing_fingerprint"],
    )
    assert rebuilt.feature_id() == CMU1_FEATURE_ID


def test_single_encoder_inference_id_unchanged():
    # 05-02 adds the bag_feature_key form of this pin.
    assert compute_inference_id(CMU1_FEATURE_ID, "pin_abmil_v1", "0" * 64) == CMU1_INFERENCE_ID


def test_bag_feature_key_contract_order_and_validation():
    a, b = "feat_" + "a" * 16, "feat_" + "b" * 16
    assert bag_feature_key([CMU1_FEATURE_ID]) == CMU1_FEATURE_ID
    assert compute_inference_id(bag_feature_key([CMU1_FEATURE_ID]), "pin_abmil_v1", "0" * 64) == CMU1_INFERENCE_ID
    assert bag_feature_key([a, b]) == f"{a}+{b}"
    assert bag_feature_key([b, a]) == f"{b}+{a}"  # contract order, never sorted
    assert compute_inference_id(bag_feature_key([a, b]), "m", "0" * 64) != compute_inference_id(
        bag_feature_key([b, a]), "m", "0" * 64
    )
    for bad in ([], [a, a], ["feat_XYZ"], [a, "feat_" + "A" * 16]):
        with pytest.raises(ValueError):
            bag_feature_key(bad)


def test_versions_pinned():
    assert FEATURE_ALGORITHM_VERSION == "1.0.0"
    assert INFERENCE_PIPELINE_VERSION == "1.1.0"
    # the same inputs re-key exactly because the version is part of the id (D-17)
    key = bag_feature_key([CMU1_FEATURE_ID])
    assert compute_inference_id(key, "pin_abmil_v1", "0" * 64) == CMU1_INFERENCE_ID
    assert CMU1_INFERENCE_ID != CMU1_INFERENCE_ID_V1_0_0


def test_identity_dataclass_fields_pinned():
    assert tuple(f.name for f in fields(FeatureCacheIdentity)) == FEATURE_CACHE_IDENTITY_FIELDS
