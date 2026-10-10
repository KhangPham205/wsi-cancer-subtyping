"""Multi-part feature bags and per-part feature compatibility (CTR-02, CTR-04; 05-CONTEXT D-20..D-23).

Everything here runs on SYNTHETIC caches: it shows the bag assembly and the compatibility rules
behave, not that any encoder or model performs. Fixtures set ``extraction_id``,
``manifest_fingerprint`` and ``created_at`` explicitly (RESEARCH P13): ``list_feature_caches``
sorts by the 1-second ``created_at`` string, so the wall clock is never relied on.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import pytest
from wsi_ai.features.feature_store import (
    FEATURE_MANIFEST,
    FeatureCacheIdentity,
    FeatureCacheWriter,
)
from wsi_ai.imaging.patch_manifest import PatchManifest
from wsi_ai.slide_identity import compute_slide_id
from wsi_ai.tasks.labels import load_labeled_dataset
from wsi_ai.tasks.task_config import TaskConfig
from wsi_ai.training.bag_dataset import FeatureBagDataset, FeatureSelector, resolve_bags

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

