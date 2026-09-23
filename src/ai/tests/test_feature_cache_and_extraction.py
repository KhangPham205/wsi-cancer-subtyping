"""Persistent feature cache and batched feature extraction."""

from __future__ import annotations

import json
import os

import numpy as np
import pytest
import torch
from conftest import build_manifest, make_tiny_encoder, requires_cuda
from wsi_ai.features.extractor import (
    EmptyManifestError,
    ExtractionOOMError,
    FeatureExtractionConfig,
    StaleManifestError,
    build_feature_identity,
    extract_features,
)
from wsi_ai.features.feature_store import (
    FEATURE_MANIFEST,
    FeatureCacheBusyError,
    FeatureCacheError,
    FeatureCacheIdentity,
    FeatureCacheWriter,
    features_root,
    find_feature_cache,
    list_feature_caches,
    open_feature_cache,
)
from wsi_ai.slide_identity import slide_file_version

CPU_CFG = FeatureExtractionConfig(batch_size=4, num_workers=0, device="cpu", precision="auto")


def identity_for(manifest, **overrides):
    base = dict(
        encoder_id="test_tiny_cnn", encoder_version="0.0.1",
        encoder_weights_sha256="synthetic-test-weights", preprocessing_fingerprint="abc",
    )
    base.update(overrides)
    return FeatureCacheIdentity.build(manifest, **base)


def run(manifest, slide_path, processed_dir, encoder=None, config=CPU_CFG, **kw):
    return extract_features(
        slide_path=slide_path,
        current_slide_version=slide_file_version(slide_path),
        manifest=manifest,
        encoder=encoder or make_tiny_encoder(),
        processed_dir=processed_dir,
        config=config,
        **kw,
    )


class CountingEncoder:
    """Wraps an encoder and counts / optionally sabotages encode calls."""

    def __init__(self, inner, fail_after: int | None = None, oom_above: int | None = None):
        self.inner = inner
        self.calls = 0
        self.fail_after = fail_after
        self.oom_above = oom_above

    def __getattr__(self, name):
        return getattr(self.inner, name)

    def encode_batch(self, batch, autocast_dtype=None):
        self.calls += 1
        if self.fail_after is not None and self.calls > self.fail_after:
            raise RuntimeError("simulated crash during extraction")
        if self.oom_above is not None and batch.shape[0] > self.oom_above:
            raise torch.cuda.OutOfMemoryError("CUDA out of memory (simulated)")
        return self.inner.encode_batch(batch, autocast_dtype)


# --------------------------------------------------------------------------- identity
class TestIdentity:
    def test_every_component_changes_the_id(self, manifest):
        base = identity_for(manifest).feature_id()
        for field, value in [
            ("encoder_id", "other"), ("encoder_version", "9"),
            ("encoder_weights_sha256", "different"), ("preprocessing_fingerprint", "xyz"),
        ]:
            assert identity_for(manifest, **{field: value}).feature_id() != base
        import dataclasses

        ident = identity_for(manifest)
        for field in ("slide_version", "manifest_fingerprint", "extraction_id", "feature_algorithm_version"):
            assert dataclasses.replace(ident, **{field: "changed"}).feature_id() != base

    def test_patch_config_changes_the_id(self, slide_path, data_dir, processed_dir, manifest):
        other = build_manifest(slide_path, data_dir, processed_dir, stride=128)
        assert identity_for(other).feature_id() != identity_for(manifest).feature_id()


# --------------------------------------------------------------------------- writer
class TestWriter:
    def test_roundtrip_alignment(self, manifest, processed_dir):
        ident = identity_for(manifest)
        emb = np.random.default_rng(0).normal(size=(manifest.patch_count, 8)).astype(np.float32)
        with FeatureCacheWriter(processed_dir, ident, manifest, 8, {"encoder_id": "t"}) as w:
            w.write_batch(np.arange(8, 16), emb[8:])  # out of order on purpose
            w.write_batch(np.array([3, 1, 0, 2]), emb[[3, 1, 0, 2]])
            w.write_batch(np.arange(4, 8), emb[4:8])
            entry = w.commit({"note": "test"})
        assert np.array_equal(entry.load_embeddings(), emb)
        table = entry.load_patch_table()
        assert np.array_equal(table["x_level0"], manifest.x_level0)
        assert table["patch_id"] == manifest.patch_ids

    def test_commit_refuses_missing_rows(self, manifest, processed_dir):
        ident = identity_for(manifest)
        with pytest.raises(FeatureCacheError, match="no embedding"):
            with FeatureCacheWriter(processed_dir, ident, manifest, 4, {}) as w:
                w.write_batch(np.arange(4), np.zeros((4, 4), np.float32))
                w.commit({})
        assert find_feature_cache(processed_dir, ident, expected_patch_count=manifest.patch_count) is None
        assert not any(p.name.startswith(".tmp-") for p in features_root(processed_dir, manifest.slide_id).iterdir())

    def test_duplicate_and_nonfinite_rows_rejected(self, manifest, processed_dir):
        with FeatureCacheWriter(processed_dir, identity_for(manifest), manifest, 4, {}) as w:
            w.write_batch(np.array([0]), np.zeros((1, 4), np.float32))
            with pytest.raises(FeatureCacheError, match="more than once"):
                w.write_batch(np.array([0]), np.zeros((1, 4), np.float32))
            with pytest.raises(FeatureCacheError, match="non-finite"):
                w.write_batch(np.array([1]), np.full((1, 4), np.nan, np.float32))

    def test_concurrent_writer_is_locked(self, manifest, processed_dir):
        ident = identity_for(manifest)
        with FeatureCacheWriter(processed_dir, ident, manifest, 4, {}):
            with pytest.raises(FeatureCacheBusyError):
                FeatureCacheWriter(processed_dir, ident, manifest, 4, {}).open()

    def test_tampered_manifest_is_not_reused(self, manifest, processed_dir):
        ident = identity_for(manifest)
        with FeatureCacheWriter(processed_dir, ident, manifest, 4, {}) as w:
            w.write_batch(np.arange(manifest.patch_count), np.zeros((manifest.patch_count, 4), np.float32))
            entry = w.commit({})
        path = entry.directory / FEATURE_MANIFEST
        meta = json.loads(path.read_text())
        meta["identity"]["encoder_id"] = "someone_else"
        path.write_text(json.dumps(meta))
        with pytest.raises(FeatureCacheError, match="identity hash"):
            open_feature_cache(entry.directory)
        assert find_feature_cache(processed_dir, ident, expected_patch_count=manifest.patch_count) is None

    def test_wrong_expected_dim_or_count(self, manifest, processed_dir):
        ident = identity_for(manifest)
        with FeatureCacheWriter(processed_dir, ident, manifest, 4, {}) as w:
            w.write_batch(np.arange(manifest.patch_count), np.zeros((manifest.patch_count, 4), np.float32))
            w.commit({})
        n = manifest.patch_count
        assert find_feature_cache(processed_dir, ident, expected_patch_count=n, expected_dim=4) is not None
        assert find_feature_cache(processed_dir, ident, expected_patch_count=n, expected_dim=1024) is None
        assert find_feature_cache(processed_dir, ident, expected_patch_count=n + 1) is None


# --------------------------------------------------------------------------- extraction
class TestExtraction:
    def test_extract_then_cache_hit(self, manifest, slide_path, processed_dir):
        enc = CountingEncoder(make_tiny_encoder())
        progress = []
        first = run(manifest, slide_path, processed_dir, enc, progress=lambda *a: progress.append(a))
        assert not first.cache_hit and enc.calls == 4  # 16 patches / batch 4
        assert first.entry.patch_count == 16 and first.entry.embedding_dim == 16
        assert progress[-1] == ("feature_extraction", 16, 16)
        runtime = first.entry.manifest["runtime"]
        assert runtime["device"]["device"] == "cpu" and runtime["precision"] == "fp32"
        assert runtime["patch_count"] == 16 and runtime["batch_size"] == 4

        second = run(manifest, slide_path, processed_dir, enc)
        assert second.cache_hit and enc.calls == 4  # nothing re-encoded
        assert second.entry.feature_id == first.entry.feature_id
        assert [m["feature_id"] for m in list_feature_caches(processed_dir, manifest.slide_id)] == [first.entry.feature_id]

    def test_embeddings_align_with_patch_rows(self, manifest, slide_path, processed_dir):
        from wsi_ai.features.encoder import preprocess_patch
        from wsi_ai.features.patch_dataset import ManifestPatchDataset

        enc = make_tiny_encoder()
        entry = run(manifest, slide_path, processed_dir, enc).entry
        emb = entry.load_embeddings()
        ds = ManifestPatchDataset(slide_path, manifest, enc.preprocessing)
        for row in (0, 5, 15):
            direct = enc.encode_batch(preprocess_patch(ds.read_image(row), enc.preprocessing)[None]).numpy()[0]
            assert np.allclose(emb[row], direct, atol=1e-5)
        ds.close()

    def test_multiworker_extraction_matches_serial(self, slide_path, data_dir, tmp_path):
        a = run(build_manifest(slide_path, data_dir, tmp_path / "a"), slide_path, tmp_path / "a")
        cfg = FeatureExtractionConfig(batch_size=5, num_workers=2, device="cpu")
        b = run(build_manifest(slide_path, data_dir, tmp_path / "b"), slide_path, tmp_path / "b", config=cfg)
        assert a.entry.feature_id == b.entry.feature_id  # runtime config is not identity
        assert np.allclose(a.entry.load_embeddings(), b.entry.load_embeddings(), atol=1e-6)

    def test_force_reextracts(self, manifest, slide_path, processed_dir):
        enc = CountingEncoder(make_tiny_encoder())
        run(manifest, slide_path, processed_dir, enc)
        out = run(manifest, slide_path, processed_dir, enc, force=True)
        assert not out.cache_hit and enc.calls == 8

    def test_stale_manifest(self, manifest, slide_path, processed_dir):
        with pytest.raises(StaleManifestError):
            extract_features(
                slide_path=slide_path, current_slide_version="0:0:0", manifest=manifest,
                encoder=make_tiny_encoder(), processed_dir=processed_dir, config=CPU_CFG,
            )

    def test_slide_change_invalidates_identity(self, manifest, slide_path, data_dir, processed_dir):
        first = run(manifest, slide_path, processed_dir).entry
        os.utime(slide_path, ns=(1, 1))  # new file version
        fresh = build_manifest(slide_path, data_dir, processed_dir)
        assert build_feature_identity(fresh, make_tiny_encoder()).feature_id() != first.feature_id

    def test_empty_manifest(self, manifest, slide_path, processed_dir):
        manifest.patch_ids = []
        with pytest.raises(EmptyManifestError):
            run(manifest, slide_path, processed_dir)

    def test_interrupted_extraction_leaves_no_valid_cache(self, manifest, slide_path, processed_dir):
        enc = CountingEncoder(make_tiny_encoder(), fail_after=2)
        with pytest.raises(RuntimeError, match="simulated crash"):
            run(manifest, slide_path, processed_dir, enc)
        ident = build_feature_identity(manifest, make_tiny_encoder())
        assert find_feature_cache(processed_dir, ident, expected_patch_count=16) is None
        root = features_root(processed_dir, manifest.slide_id)
        assert [p.name for p in root.iterdir() if not p.name.startswith(".lock-")] == []
        # A later run succeeds (lock released, no stale partial state).
        assert not run(manifest, slide_path, processed_dir).cache_hit

    def test_oom_split_batch_keeps_every_patch(self, manifest, slide_path, tmp_path, data_dir):
        reference = run(manifest, slide_path, tmp_path / "ref").entry.load_embeddings()
        other = build_manifest(slide_path, data_dir, tmp_path / "oom")
        enc = CountingEncoder(make_tiny_encoder(), oom_above=1)
        entry = run(other, slide_path, tmp_path / "oom", enc).entry
        assert entry.manifest["runtime"]["oom_events"] > 0
        assert entry.manifest["runtime"]["smallest_batch_used"] == 1
        assert np.allclose(entry.load_embeddings(), reference, atol=1e-6)

    def test_oom_fail_policy(self, manifest, slide_path, processed_dir):
        cfg = FeatureExtractionConfig(batch_size=4, num_workers=0, device="cpu", oom_policy="fail")
        enc = CountingEncoder(make_tiny_encoder(), oom_above=2)
        with pytest.raises(ExtractionOOMError, match="smaller"):
            run(manifest, slide_path, processed_dir, enc, config=cfg)
        assert find_feature_cache(
            processed_dir, build_feature_identity(manifest, make_tiny_encoder()), expected_patch_count=16
        ) is None

    @requires_cuda
    def test_cuda_extraction(self, manifest, slide_path, processed_dir):
        enc = make_tiny_encoder(device="cuda")
        cfg = FeatureExtractionConfig(batch_size=8, num_workers=0, device="cuda", precision="fp16")
        entry = run(manifest, slide_path, processed_dir, enc, config=cfg).entry
        rt = entry.manifest["runtime"]
        assert rt["device"]["device"].startswith("cuda") and rt["precision"] == "fp16-autocast"
        assert rt["peak_gpu_memory_allocated_bytes"] > 0
        assert np.isfinite(entry.load_embeddings()).all()
