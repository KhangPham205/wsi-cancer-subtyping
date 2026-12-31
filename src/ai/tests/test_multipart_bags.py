"""Multi-part feature bags and per-part feature compatibility (CTR-02, CTR-04; 05-CONTEXT D-20..D-23).

Everything here runs on SYNTHETIC caches: it shows the bag assembly and the compatibility rules
behave, not that any encoder or model performs. Fixtures set ``extraction_id``,
``manifest_fingerprint`` and ``created_at`` explicitly (RESEARCH P13): ``list_feature_caches``
sorts by the 1-second ``created_at`` string, so the wall clock is never relied on.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from wsi_ai.features.feature_store import (
    FEATURE_MANIFEST,
    FeatureCacheError,
    FeatureCacheIdentity,
    FeatureCacheWriter,
    list_feature_caches,
)
from wsi_ai.imaging.patch_manifest import PatchManifest
from wsi_ai.models.abmil import ABMILConfig
from wsi_ai.models.checkpoint import (
    CROSS_PART_IDENTITY_KEYS,
    ENCODER_IDENTITY_KEYS,
    PROVENANCE_SYNTHETIC,
    CheckpointContract,
    check_feature_compatibility,
    check_features_compatibility,
    software_versions,
)
from wsi_ai.slide_identity import compute_slide_id
from wsi_ai.tasks.labels import load_labeled_dataset
from wsi_ai.tasks.task_config import TaskConfig
from wsi_ai.training.bag_dataset import BagPart, FeatureBagDataset, FeatureSelector, resolve_bags

PATCH_CFG = {
    "output_width": 256, "output_height": 256, "resolution_mode": "native_level",
    "target_mpp_x": None, "target_mpp_y": None, "native_level": 0,
}
EXT_A = "ext_" + "a" * 16
EXT_B = "ext_" + "b" * 16
FP_A = "a" * 64
FP_B = "b" * 64
T_OLD = "2026-01-01T00:00:00Z"
T_NEW = "2026-02-01T00:00:00Z"


def _write_top_stride(processed: Path, slide_id: str, extraction_id: str, sx: int = 256, sy: int = 256) -> None:
    """Sibling ``patch_manifest.json`` with a top-level level-0 stride (19-08)."""
    pm_dir = processed / slide_id / extraction_id
    pm_dir.mkdir(parents=True, exist_ok=True)
    (pm_dir / "patch_manifest.json").write_text(json.dumps({"stride": {"x": sx, "y": sy}}))


def _manifest(slide_id: str, n: int, extraction_id: str, fingerprint: str) -> PatchManifest:
    xs = np.arange(n, dtype=np.int64) * 256
    return PatchManifest(
        directory=Path("/nonexistent"),
        metadata={
            "slide_id": slide_id, "slide_version": "1:1:1", "extraction_id": extraction_id,
            "extraction_config": PATCH_CFG, "native_level": 0, "native_level_downsample": 1.0,
            "footprint": {"width": 256, "height": 256}, "coordinate_system": "level0_wsi_pixels",
            "patch_count": n,
        },
        patch_ids=[f"p{i:06d}" for i in range(n)],
        x_level0=xs, y_level0=np.zeros(n, np.int64),
        width_level0=np.full(n, 256, np.int64), height_level0=np.full(n, 256, np.int64),
        output_width=256, output_height=256, tissue_fraction=np.ones(n, np.float32),
        _fingerprint=fingerprint,
    )


def write_cache(
    processed: Path,
    slide_id: str,
    *,
    encoder_id: str,
    dim: int,
    n: int,
    extraction_id: str = EXT_A,
    fingerprint: str = FP_A,
    created_at: str = T_OLD,
    emb: np.ndarray | None = None,
) -> str:
    """Write one completed synthetic cache and pin its ``created_at``; return its feature_id."""
    manifest = _manifest(slide_id, n, extraction_id, fingerprint)
    identity = FeatureCacheIdentity.build(
        manifest, encoder_id=encoder_id, encoder_version="0.0.1",
        encoder_weights_sha256=f"weights-{encoder_id}", preprocessing_fingerprint=f"fp-{encoder_id}",
    )
    if emb is None:
        emb = ((np.arange(n * dim) % 97) / 7.0).astype(np.float32).reshape(n, dim)
    with FeatureCacheWriter(processed, identity, manifest, dim, {"encoder_id": encoder_id}) as w:
        w.write_batch(np.arange(n), emb)
        entry = w.commit({"note": "synthetic"})
    path = entry.directory / FEATURE_MANIFEST
    data = json.loads(path.read_text())
    data["created_at"] = created_at
    path.write_text(json.dumps(data, indent=2))
    return entry.feature_id


def make_dataset(tmp_path: Path, slide_refs: list[str]):
    task = TaskConfig(task_id="synthetic_task", task_name="Synthetic", label_mapping={"neg": 0, "pos": 1})
    rows = ["slide_id,slide_ref,patient_id,class_label"]
    ids = []
    for i, ref in enumerate(slide_refs):
        sid = compute_slide_id(ref)
        ids.append(sid)
        rows.append(f"{sid},{ref},P{i},{task.class_names[i % 2]}")
    csv = tmp_path / "labels.csv"
    csv.write_text("\n".join(rows) + "\n")
    return load_labeled_dataset(csv, task), ids


def selector(encoder_id: str) -> FeatureSelector:
    return FeatureSelector(
        encoder_id=encoder_id,
        encoder_weights_sha256=f"weights-{encoder_id}",
        preprocessing_fingerprint=f"fp-{encoder_id}",
        patch_signature=PATCH_CFG,
    )


def tensor_digest(tensor) -> str:
    return hashlib.sha256(tensor.numpy().tobytes()).hexdigest()


# --------------------------------------------------------------------------- #
# Pins, written first on the UNMODIFIED bag_dataset.py (single-part == Phase 3)
# --------------------------------------------------------------------------- #
def test_single_selector_behaviour_unchanged(tmp_path):
    ds, (sid, other) = make_dataset(tmp_path, ["synthetic/s0.tif", "synthetic/s1.tif"])
    processed = tmp_path / "processed"
    old = write_cache(processed, sid, encoder_id="enc_a", dim=8, n=30, extraction_id=EXT_A, created_at=T_OLD)
    new = write_cache(
        processed, sid, encoder_id="enc_a", dim=8, n=30, extraction_id=EXT_B, fingerprint=FP_B, created_at=T_NEW,
    )

    bags, missing, notes = resolve_bags(processed, ds, [sid], selector("enc_a"))
    assert [b.feature_id for b in bags] == [new]
    assert missing == []
    assert notes == [f"{sid}: 2 compatible feature caches; using newest {new}."]
    assert old != new

    bags, missing, notes = resolve_bags(processed, ds, [sid, other], selector("enc_a"))
    assert [b.slide_id for b in bags] == [sid]
    assert missing == [other]

    bags, missing, notes = resolve_bags(processed, ds, [sid], selector("enc_missing"))
    assert bags == [] and missing == [sid] and notes == []


# sha256 of tensor.numpy().tobytes() for slide 0 of the fixture below, captured on the unmodified
# Phase 3 bag_dataset.py (training, max_instances=12, seed=3). Never edit these literals.
PHASE3_SUBSAMPLE_DIGESTS = {
    1: "697828bae1b32ac0e0db10dfbf0aee7f28c7c0b5afa1814734af07d23c949030",
    2: "d2cd4d365a83115fccb1745a8bdfe19abdb9589d26c83f45ffcac3595cfbeefd",
}
PHASE3_FULL_DIGEST = "fde65c05573345c10e2003f38ea27b1e680bf5ab7d829953a25c18e3e445bb07"


def test_single_part_bag_byte_identical_to_phase3_subsample(tmp_path):
    ds, (sid,) = make_dataset(tmp_path, ["synthetic/s0.tif"])
    processed = tmp_path / "processed"
    write_cache(processed, sid, encoder_id="enc_a", dim=8, n=40)
    bags, missing, _ = resolve_bags(processed, ds, [sid], selector("enc_a"))
    assert not missing
    train = FeatureBagDataset(bags, training=True, max_instances=12, seed=3)
    for epoch, digest in PHASE3_SUBSAMPLE_DIGESTS.items():
        train.set_epoch(epoch)
        tensor = train[0][0]
        assert tuple(tensor.shape) == (12, 8) and str(tensor.dtype) == "torch.float32"
        assert tensor_digest(tensor) == digest
    evaluation = FeatureBagDataset(bags, training=False, max_instances=12)
    assert tensor_digest(evaluation[0][0]) == PHASE3_FULL_DIGEST


def test_default_dataset_yields_none_coords(tmp_path):
    """Default path (v1 ABMIL/dual-path) never reads a stride (19-08)."""
    ds, (sid,) = make_dataset(tmp_path, ["synthetic/s0.tif"])
    processed = tmp_path / "processed"
    write_cache(processed, sid, encoder_id="enc_a", dim=8, n=20)
    bags, missing, _ = resolve_bags(processed, ds, [sid], selector("enc_a"))
    assert not missing
    emb, coords, label, out_sid = FeatureBagDataset(bags)[0]
    assert coords is None
    assert tuple(emb.shape) == (20, 8) and out_sid == sid


def test_with_coords_true_exact_and_aligned_through_subsampling(tmp_path):
    """Opt-in coords come from the top-level level-0 stride and share the keep set."""
    ds, (sid,) = make_dataset(tmp_path, ["synthetic/s0.tif"])
    processed = tmp_path / "processed"
    write_cache(processed, sid, encoder_id="enc_a", dim=8, n=40)
    _write_top_stride(processed, sid, EXT_A, 256, 256)
    bags, missing, _ = resolve_bags(processed, ds, [sid], selector("enc_a"))
    assert not missing
    full = FeatureBagDataset(bags, with_coords=True)
    emb_full, coords_full, _, _ = full[0]
    assert coords_full is not None and tuple(coords_full.shape) == (40, 2)
    assert str(coords_full.dtype) == "torch.int64"
    assert coords_full.numpy().tolist() == [[0, i] for i in range(40)]
    sub = FeatureBagDataset(bags, training=True, max_instances=12, seed=3, with_coords=True)
    sub.set_epoch(2)
    emb_sub, coords_sub, _, _ = sub[0]
    assert coords_sub is not None and tuple(coords_sub.shape) == (12, 2)
    keep = np.sort(np.random.default_rng([3, 2, 0]).choice(40, size=12, replace=False))
    assert np.array_equal(coords_sub.numpy(), coords_full.numpy()[keep])
    assert np.array_equal(emb_sub.numpy(), emb_full.numpy()[keep])


# --------------------------------------------------------------------------- #
# Two-part bag (tracer): resolve -> parts -> shared-keep concat -> bag key
# --------------------------------------------------------------------------- #
def _index_emb(n: int, dim: int) -> np.ndarray:
    """Column 0 encodes the row index, so a shared keep set is visible across parts."""
    emb = np.random.default_rng(dim).normal(size=(n, dim)).astype(np.float32)
    emb[:, 0] = np.arange(n, dtype=np.float32)
    return emb


def test_two_part_bag_concat_order_and_shared_keep(tmp_path):
    from wsi_ai.inference.results import bag_feature_key

    ds, (sid,) = make_dataset(tmp_path, ["synthetic/s0.tif"])
    processed = tmp_path / "processed"
    n = 40
    emb_a, emb_b = _index_emb(n, 16), _index_emb(n, 8)
    fid_a = write_cache(processed, sid, encoder_id="enc_a", dim=16, n=n, emb=emb_a)
    fid_b = write_cache(processed, sid, encoder_id="enc_b", dim=8, n=n, emb=emb_b)

    bags, missing, notes = resolve_bags(processed, ds, [sid], [selector("enc_a"), selector("enc_b")])
    assert missing == [] and notes == []
    (bag,) = bags
    assert [p.feature_id for p in bag.parts] == [fid_a, fid_b]
    assert [p.embedding_dim for p in bag.parts] == [16, 8] and bag.embedding_dim == 24
    assert bag.feature_id == bag_feature_key([fid_a, fid_b]) and bag.extraction_id == EXT_A

    # reversed selector order reverses the parts
    rbags, _, _ = resolve_bags(processed, ds, [sid], [selector("enc_b"), selector("enc_a")])
    assert [p.feature_id for p in rbags[0].parts] == [fid_b, fid_a]

    full = FeatureBagDataset(bags, training=True, max_instances=n)  # max == patch_count keeps all rows
    tensor = full[0][0]
    assert tuple(tensor.shape) == (n, 24) and str(tensor.dtype) == "torch.float32"
    assert np.array_equal(tensor.numpy()[:, :16], emb_a) and np.array_equal(tensor.numpy()[:, 16:], emb_b)

    sub = FeatureBagDataset(bags, training=True, max_instances=n - 1, seed=3)
    sub.set_epoch(2)
    t = sub[0][0].numpy()
    assert t.shape == (n - 1, 24)
    assert np.array_equal(t[:, 0], t[:, 16])  # one shared keep set
    kept = t[:, 0].astype(int)
    assert np.array_equal(t[:, :16], emb_a[kept]) and np.array_equal(t[:, 16:], emb_b[kept])


# --------------------------------------------------------------------------- #
# Extraction grouping edge cases (D-21)
# --------------------------------------------------------------------------- #
def test_incomplete_newer_extraction_skipped_for_complete_older(tmp_path):
    ds, (sid,) = make_dataset(tmp_path, ["synthetic/s0.tif"])
    processed = tmp_path / "processed"
    a1 = write_cache(processed, sid, encoder_id="enc_a", dim=8, n=20, extraction_id=EXT_A, created_at=T_OLD)
    a2 = write_cache(processed, sid, encoder_id="enc_b", dim=8, n=20, extraction_id=EXT_A, created_at=T_OLD)
    write_cache(
        processed, sid, encoder_id="enc_a", dim=8, n=20, extraction_id=EXT_B, fingerprint=FP_B, created_at=T_NEW,
    )
    bags, missing, _ = resolve_bags(processed, ds, [sid], [selector("enc_a"), selector("enc_b")])
    assert missing == []
    assert [p.feature_id for p in bags[0].parts] == [a1, a2]
    assert bags[0].extraction_id == EXT_A


def test_parts_from_different_extractions_never_combined(tmp_path):
    ds, (sid,) = make_dataset(tmp_path, ["synthetic/s0.tif"])
    processed = tmp_path / "processed"
    write_cache(processed, sid, encoder_id="enc_a", dim=8, n=20, extraction_id=EXT_A, created_at=T_OLD)
    write_cache(
        processed, sid, encoder_id="enc_b", dim=8, n=20, extraction_id=EXT_B, fingerprint=FP_B, created_at=T_NEW,
    )
    bags, missing, notes = resolve_bags(processed, ds, [sid], [selector("enc_a"), selector("enc_b")])
    assert bags == [] and missing == [sid]
    assert len(notes) == 1 and "different extractions are never combined" in notes[0]


def test_extraction_pin_filters_candidates(tmp_path):
    ds, (sid,) = make_dataset(tmp_path, ["synthetic/s0.tif"])
    processed = tmp_path / "processed"
    sels = [selector("enc_a"), selector("enc_b")]
    for enc in ("enc_a", "enc_b"):
        write_cache(processed, sid, encoder_id=enc, dim=8, n=20, extraction_id=EXT_A, created_at=T_OLD)
        write_cache(
            processed, sid, encoder_id=enc, dim=8, n=20, extraction_id=EXT_B, fingerprint=FP_B, created_at=T_NEW,
        )
    bags, _, _ = resolve_bags(processed, ds, [sid], sels)
    assert bags[0].extraction_id == EXT_B  # unpinned: newest complete group
    bags, missing, _ = resolve_bags(processed, ds, [sid], sels, extraction_ids={sid: EXT_A})
    assert missing == [] and bags[0].extraction_id == EXT_A
    bags, missing, _ = resolve_bags(processed, ds, [sid], sels, extraction_ids={sid: "ext_" + "c" * 16})
    assert bags == [] and missing == [sid]
    bags, missing, _ = resolve_bags(processed, ds, [sid], selector("enc_a"), extraction_ids={sid: EXT_A})
    assert bags[0].extraction_id == EXT_A and len(bags[0].parts) == 1


def test_part_row_count_mismatch_raises(tmp_path):
    ds, (sid,) = make_dataset(tmp_path, ["synthetic/s0.tif"])
    processed = tmp_path / "processed"
    write_cache(processed, sid, encoder_id="enc_a", dim=16, n=20)
    write_cache(processed, sid, encoder_id="enc_b", dim=8, n=20)
    short = write_cache(processed, sid, encoder_id="enc_c", dim=8, n=19)
    (bag,) = resolve_bags(processed, ds, [sid], [selector("enc_a"), selector("enc_b")])[0]
    short_dir = bag.parts[1].feature_dir.parent / short
    bad_part = BagPart(short, short_dir, "enc_c", 8, json.loads((short_dir / FEATURE_MANIFEST).read_text()))
    bad = replace(bag, parts=(bag.parts[0], bad_part))  # patch_count stays 20, the part has 19 rows
    with pytest.raises(FeatureCacheError, match="has 19 rows, expected 20"):
        FeatureBagDataset([bad], training=False)[0]


# --------------------------------------------------------------------------- #
# Per-part and cross-part compatibility (D-23)
# --------------------------------------------------------------------------- #
def _encoder_entry(role: str, enc: str, dim: int) -> dict:
    return {
        "role": role, "encoder_id": enc, "encoder_version": "0.0.1",
        "encoder_weights_sha256": f"weights-{enc}", "preprocessing_fingerprint": f"fp-{enc}",
        "embedding_dim": dim, "license": None,
    }


def _contract(encoders: list[dict]) -> CheckpointContract:
    total = sum(e["embedding_dim"] for e in encoders)
    first = {k: encoders[0][k] for k in ENCODER_IDENTITY_KEYS}
    return CheckpointContract(
        model_id="synthetic_model", model_version="0.0.1", architecture="abmil",
        model_config=ABMILConfig(in_dim=total, num_classes=2).to_dict(),
        task={"task_id": "t", "task_name": "T", "label_mapping": {"a": 0, "b": 1}, "num_classes": 2,
              "prediction_unit": "slide"},
        embedding_dim=total, encoder=first, patch_extraction=dict(PATCH_CFG),
        feature_algorithm={"name": "frozen_encoder_patch_features", "version": "1.0.0"},
        training={"note": "synthetic"}, software=software_versions(), provenance=PROVENANCE_SYNTHETIC,
        format_version="1.1", encoders=encoders,
    )


def _manifests(tmp_path, **second):
    tmp_path.mkdir(parents=True, exist_ok=True)
    ds, (sid,) = make_dataset(tmp_path, ["synthetic/s0.tif"])
    processed = tmp_path / "processed"
    write_cache(processed, sid, encoder_id="enc_a", dim=16, n=20)
    write_cache(processed, sid, encoder_id="enc_b", dim=8, n=20, **second)
    sel = [selector("enc_a"), selector("enc_b")]
    return [next(m for m in list_feature_caches(processed, sid) if s.matches(m)) for s in sel]


TWO_PARTS = [_encoder_entry("part0", "enc_a", 16), _encoder_entry("part1", "enc_b", 8)]


def test_check_features_compatibility_multi_part_and_cross_part_errors(tmp_path):
    contract = _contract(TWO_PARTS)
    ma, mb = _manifests(tmp_path)
    assert check_features_compatibility(contract, [ma, mb]) == []

    bad = json.loads(json.dumps(mb))
    bad["identity"]["encoder_weights_sha256"] = "other"
    problems = check_features_compatibility(contract, [ma, bad])
    assert len(problems) == 1 and problems[0].startswith("part 1 (part1): encoder_weights_sha256")

    swapped = check_features_compatibility(contract, [mb, ma])
    assert any(p.startswith("part 0 (part0): ") for p in swapped)
    assert any(p.startswith("part 1 (part1): ") for p in swapped)

    # exactly one cross-part key differs -> exactly one cross-part problem naming it
    for key in CROSS_PART_IDENTITY_KEYS:
        changed = json.loads(json.dumps(mb))
        changed["identity"][key] = "different"
        problems = check_features_compatibility(contract, [ma, changed])
        assert [p for p in problems if p.startswith(f"{key}: ")] and len(problems) == 1, (key, problems)
    changed = json.loads(json.dumps(mb))
    changed["patch_count"] = 21
    problems = check_features_compatibility(contract, [ma, changed])
    assert len(problems) == 1 and problems[0].startswith("patch_count: ")

    other_ext = _manifests(tmp_path / "x", extraction_id=EXT_B, fingerprint=FP_B)
    problems = check_features_compatibility(contract, other_ext)
    assert any(p.startswith("extraction_id: ") for p in problems)


def test_single_part_wrapper_messages_unchanged():
    # Captured from the Phase 3 check_feature_compatibility before it became a wrapper.
    expected = [
        "encoder_id: model expects 'enc_a', features have 'other_enc'",
        "encoder_version: model expects '0.0.1', features have '9'",
        "encoder_weights_sha256: model expects 'weights-enc_a', features have 'other'",
        "preprocessing_fingerprint: model expects 'fp-enc_a', features have 'zzz'",
        "feature_algorithm: model expects 'frozen_encoder_patch_features', features have 'x'",
        "feature_algorithm_version: model expects '1.0.0', features have '2.0.0'",
        "embedding_dim: model expects 16, features have 1024",
        "patch output_width: model expects 256, patches have 224",
        "patch native_level: model expects 0, patches have 2",
    ]
    contract = _contract([_encoder_entry("primary", "enc_a", 16)])
    manifest = {
        "identity": {
            "encoder_id": "other_enc", "encoder_version": "9", "encoder_weights_sha256": "other",
            "preprocessing_fingerprint": "zzz", "feature_algorithm": "x", "feature_algorithm_version": "2.0.0",
        },
        "embedding_dim": 1024,
        "source_patch_manifest": {"extraction_config": {**PATCH_CFG, "output_width": 224, "native_level": 2}},
    }
    assert check_feature_compatibility(contract, manifest) == expected
    assert check_features_compatibility(contract, [manifest]) == expected


def test_check_features_compatibility_empty_and_single(tmp_path):
    ma, _ = _manifests(tmp_path)
    one = _contract([TWO_PARTS[0]])
    assert check_features_compatibility(one, []) == ["feature parts: model expects 1 part(s), got 0"]
    assert check_features_compatibility(_contract(TWO_PARTS), []) == [
        "feature parts: model expects 2 part(s), got 0"
    ]
    assert check_features_compatibility(one, [ma]) == []
    assert check_feature_compatibility(one, ma) == []
    assert len(check_features_compatibility(one, [ma, ma])) == 1

