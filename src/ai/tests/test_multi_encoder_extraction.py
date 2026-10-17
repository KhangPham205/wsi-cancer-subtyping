"""Read-once multi-encoder extraction (Phase 8, plans 08-06 and 08-07).

08-06: raw uint8 dataset mode, the two-phase ``finalize``/``publish`` writer split and the composite
feature-job key. 08-07: ``extract_features_multi`` (single read, one cache per encoder, all-or-nothing
publish, per-encoder OOM split and precision). All fixtures are synthetic: these tests verify software
behaviour (pixels, ordering, atomic publish), not model quality.
"""

from __future__ import annotations

import json
from contextlib import ExitStack

import h5py
import numpy as np
import pytest
import torch
from conftest import (
    REAL_ENCODER_WEIGHTS_DIR,
    REPO_ROOT,
    make_tiny_encoder,
    requires_cuda,
    requires_real_encoder,
)
from test_feature_cache_and_extraction import CountingEncoder
from torch.utils.data import DataLoader

from wsi_ai.features.encoder import UnsupportedPreprocessingError
from wsi_ai.features.encoder_specs import (
    IMAGENET_MEAN,
    IMAGENET_STD,
    PreprocessingConfig,
)
from wsi_ai.features.extractor import (
    ExtractionOOMError,
    FeatureExtractionConfig,
    extract_features,
    extract_features_multi,
)
from wsi_ai.features.feature_store import (
    FEATURE_MANIFEST,
    FeatureCacheError,
    FeatureCacheIdentity,
    FeatureCacheWriter,
    feature_job_key,
    features_root,
    find_feature_cache,
    open_feature_cache,
)
from wsi_ai.features.patch_dataset import ManifestPatchDataset
from wsi_ai.slide_identity import slide_file_version


def identity_for(manifest, **overrides):
    base = dict(
        encoder_id="test_tiny_cnn", encoder_version="0.0.1",
        encoder_weights_sha256="synthetic-test-weights", preprocessing_fingerprint="abc",
    )
    base.update(overrides)
    return FeatureCacheIdentity.build(manifest, **base)


def two_identities(manifest):
    return (
        identity_for(manifest, encoder_id="enc_alpha"),
        identity_for(manifest, encoder_id="enc_beta", preprocessing_fingerprint="def"),
    )


def tmp_dirs(processed_dir, manifest):
    root = features_root(processed_dir, manifest.slide_id)
    return [p for p in root.iterdir() if p.name.startswith(".tmp-")] if root.exists() else []


def pixel_features(batch: torch.Tensor) -> tuple[np.ndarray, np.ndarray]:
    """Deterministic embeddings derived from uint8 pixels: channel means (dim 3), std (dim 1)."""
    flat = batch.to(torch.float32)
    means = flat.mean(dim=(2, 3)).numpy()
    std = flat.flatten(1).std(dim=1, unbiased=False).numpy().reshape(-1, 1)
    return means.astype(np.float32), std.astype(np.float32)


# --------------------------------------------------------------------------- raw dataset
class TestRawDataset:
    def test_raw_dataset_returns_phase2_uint8_pixels(self, slide_path, manifest):
        ds = ManifestPatchDataset(slide_path, manifest, raw=True)
        try:
            for i in (0, manifest.patch_count // 2, manifest.patch_count - 1):
                tensor, row = ds[i]
                expected = np.asarray(ds.read_image(row).convert("RGB"), dtype=np.uint8).transpose(2, 0, 1)
                assert row == i
                assert tensor.dtype == torch.uint8
                assert tuple(tensor.shape) == (3, manifest.output_height, manifest.output_width)
                assert tensor.is_contiguous()
                assert np.array_equal(tensor.numpy(), expected)
        finally:
            ds.close()

    def test_dataset_requires_preprocessing_unless_raw(self, slide_path, manifest):
        with pytest.raises(ValueError, match="preprocessing is required unless raw=True"):
            ManifestPatchDataset(slide_path, manifest)
        with pytest.raises(ValueError, match="preprocessing is required unless raw=True"):
            ManifestPatchDataset(slide_path, manifest, None, raw=False)
        ManifestPatchDataset(slide_path, manifest, raw=True).close()

    def test_positional_callers_are_unchanged(self, slide_path, manifest):
        cfg = PreprocessingConfig(resize_to=64, interpolation="bilinear", mean=IMAGENET_MEAN, std=IMAGENET_STD)
        ds = ManifestPatchDataset(slide_path, manifest, cfg, [2, 0])
        try:
            tensor, row = ds[0]
            assert row == 2
            assert tensor.dtype == torch.float32 and tuple(tensor.shape) == (3, 64, 64)
            assert len(ds) == 2
        finally:
            ds.close()

    def test_raw_multiworker_loader_preserves_order(self, slide_path, manifest):
        ds = ManifestPatchDataset(slide_path, manifest, raw=True)
        loader = DataLoader(ds, batch_size=5, shuffle=False, num_workers=2)
        rows: list[int] = []
        first_pixels: dict[int, np.ndarray] = {}
        for batch, batch_rows in loader:
            rows.extend(int(r) for r in batch_rows)
            for k, r in enumerate(batch_rows.tolist()):
                first_pixels[r] = batch[k].numpy()
        assert rows == list(range(manifest.patch_count))
        # Pixels reached the right row, not just the right index.
        main = ManifestPatchDataset(slide_path, manifest, raw=True)
        try:
            for r in (0, manifest.patch_count - 1):
                assert np.array_equal(first_pixels[r], main[r][0].numpy())
        finally:
            main.close()
            ds.close()


# --------------------------------------------------------------------------- writer split
class TestWriterSplit:
    def test_raw_dataset_feeds_two_writers_published_in_order(self, slide_path, manifest, processed_dir):
        ident_a, ident_b = two_identities(manifest)
        ds = ManifestPatchDataset(slide_path, manifest, raw=True)
        loader = DataLoader(ds, batch_size=8, num_workers=0, shuffle=False)
        with ExitStack() as stack:
            wa = stack.enter_context(FeatureCacheWriter(processed_dir, ident_a, manifest, 3, {"encoder_id": "a"}))
            wb = stack.enter_context(FeatureCacheWriter(processed_dir, ident_b, manifest, 1, {"encoder_id": "b"}))
            for batch, rows in loader:
                means, std = pixel_features(batch)
                wa.write_batch(rows.numpy(), means)
                wb.write_batch(rows.numpy(), std)
            wa.finalize({"note": "a"})
            wb.finalize({"note": "b"})
            # Finalized but not yet published: nothing is visible to readers.
            assert find_feature_cache(processed_dir, ident_a, expected_patch_count=manifest.patch_count) is None
            assert find_feature_cache(processed_dir, ident_b, expected_patch_count=manifest.patch_count) is None
            entries = [wa.publish(), wb.publish()]
        ds.close()

        assert entries[0].feature_id == ident_a.feature_id() != entries[1].feature_id == ident_b.feature_id()
        assert entries[0].identity["extraction_id"] == entries[1].identity["extraction_id"] == manifest.extraction_id
        assert entries[0].patch_count == entries[1].patch_count == manifest.patch_count
        for ident, entry in zip((ident_a, ident_b), entries, strict=True):
            reopened = open_feature_cache(
                entry.directory, expected_identity=ident, expected_patch_count=manifest.patch_count,
                expected_dim=entry.embedding_dim,
            )
            assert reopened.feature_id == entry.feature_id
        assert tmp_dirs(processed_dir, manifest) == []

        # Embedding row i is manifest row i: recompute from the pixels one at a time.
        probe = ManifestPatchDataset(slide_path, manifest, raw=True)
        try:
            emb_a = entries[0].load_embeddings()
            emb_b = entries[1].load_embeddings()
            for i in range(manifest.patch_count):
                means, std = pixel_features(probe[i][0].unsqueeze(0))
                assert np.allclose(emb_a[i], means[0], atol=1e-4)
                assert np.allclose(emb_b[i], std[0], atol=1e-4)
        finally:
            probe.close()

    def test_writer_commit_equals_finalize_then_publish(self, manifest, processed_dir, tmp_path):
        ident = identity_for(manifest)
        emb = np.random.default_rng(1).normal(size=(manifest.patch_count, 6)).astype(np.float32)
        rows = np.arange(manifest.patch_count)

        with FeatureCacheWriter(processed_dir, ident, manifest, 6, {"encoder_id": "t"}) as w:
            w.write_batch(rows, emb)
            via_commit = w.commit({"note": "x"})
        commit_json = json.loads((via_commit.directory / FEATURE_MANIFEST).read_text())
        commit_emb = via_commit.load_embeddings()
        with h5py.File(via_commit.directory / "features.h5", "r") as f:
            commit_keys = sorted(f.keys())

        other_processed = tmp_path / "processed_two_phase"
        other_processed.mkdir()
        with FeatureCacheWriter(other_processed, ident, manifest, 6, {"encoder_id": "t"}) as w:
            w.write_batch(rows, emb)
            w.finalize({"note": "x"})
            via_split = w.publish()
        split_json = json.loads((via_split.directory / FEATURE_MANIFEST).read_text())
        with h5py.File(via_split.directory / "features.h5", "r") as f:
            split_keys = sorted(f.keys())

        assert sorted(split_json) == sorted(commit_json)
        for key in commit_json:
            if key != "created_at":
                assert split_json[key] == commit_json[key], key
        assert split_keys == commit_keys
        assert np.array_equal(via_split.load_embeddings(), commit_emb)

    def test_finalized_unpublished_writer_is_aborted_on_exit(self, manifest, processed_dir):
        ident = identity_for(manifest)
        with FeatureCacheWriter(processed_dir, ident, manifest, 2, {}) as w:
            w.write_batch(np.arange(manifest.patch_count), np.zeros((manifest.patch_count, 2), np.float32))
            w.finalize({})
            tmp = w.tmp_dir
            assert tmp.exists()
        assert not tmp.exists()
        assert not w.final_dir.exists()
        assert tmp_dirs(processed_dir, manifest) == []
        assert find_feature_cache(processed_dir, ident, expected_patch_count=manifest.patch_count) is None
        # The lock was released: a fresh writer can take it and publish.
        with FeatureCacheWriter(processed_dir, ident, manifest, 2, {}) as again:
            again.write_batch(np.arange(manifest.patch_count), np.ones((manifest.patch_count, 2), np.float32))
            entry = again.commit({})
        assert entry.patch_count == manifest.patch_count

    def test_publish_requires_finalize(self, manifest, processed_dir):
        ident = identity_for(manifest)
        with pytest.raises(FeatureCacheError, match="finalize"):
            with FeatureCacheWriter(processed_dir, ident, manifest, 2, {}) as w:
                w.write_batch(np.arange(manifest.patch_count), np.zeros((manifest.patch_count, 2), np.float32))
                w.publish()
        assert not w.final_dir.exists()
        assert tmp_dirs(processed_dir, manifest) == []

    def test_finalize_refuses_missing_rows(self, manifest, processed_dir):
        ident = identity_for(manifest)
        with pytest.raises(FeatureCacheError, match="no embedding"):
            with FeatureCacheWriter(processed_dir, ident, manifest, 2, {}) as w:
                w.write_batch(np.arange(3), np.zeros((3, 2), np.float32))
                w.finalize({})
        assert tmp_dirs(processed_dir, manifest) == []


class TestFeatureJobKey:
    A = "feat_" + "a" * 16
    B = "feat_" + "b" * 16

    def test_feature_job_key(self):
        assert feature_job_key([self.B]) == self.B
        assert feature_job_key([self.B, self.A, self.B]) == f"{self.A}+{self.B}"
        assert feature_job_key([self.A, self.B]) == feature_job_key([self.B, self.A])
        with pytest.raises(ValueError):
            feature_job_key([])
        with pytest.raises(ValueError):
            feature_job_key(["slide_" + "a" * 16])
        with pytest.raises(ValueError):
            feature_job_key([self.A, "feat_" + "a" * 15 + "+"])


# --------------------------------------------------------------------------- multi extraction (08-07)
MULTI_CFG = FeatureExtractionConfig(batch_size=4, num_workers=0, device="cpu", precision="auto")


def torch_enc(encoder_id: str, dim: int = 16, **kw):
    return make_tiny_encoder(encoder_id=encoder_id, embedding_dim=dim, resize_to=64, resize_backend="torch", **kw)


def three_encoders():
    """Two torch-backend encoders sharing one preprocessing fingerprint plus one without a resize."""
    return [
        torch_enc("enc_alpha", 16),
        torch_enc("enc_beta", 8),
        make_tiny_encoder(encoder_id="enc_gamma", embedding_dim=16, resize_to=None),
    ]


def run_multi(manifest, slide_path, processed_dir, encoders, config=MULTI_CFG, **kw):
    return extract_features_multi(
        slide_path=slide_path,
        current_slide_version=slide_file_version(slide_path),
        manifest=manifest,
        encoders=encoders,
        processed_dir=processed_dir,
        config=config,
        **kw,
    )


class TestMultiExtraction:
    def test_multi_single_read_writes_one_cache_per_encoder(
        self, slide_path, manifest, processed_dir, monkeypatch
    ):
        from wsi_ai.features import patch_dataset

        reads: list[int] = []
        real_read = patch_dataset.read_patch

        def counting_read(osr, record, config):
            reads.append(1)
            return real_read(osr, record, config)

        monkeypatch.setattr(patch_dataset, "read_patch", counting_read)
        encoders = three_encoders()
        outcomes = run_multi(manifest, slide_path, processed_dir, encoders)

        assert len(reads) == manifest.patch_count  # every patch read exactly once, not once per encoder
        assert [o.entry.identity["encoder_id"] for o in outcomes] == ["enc_alpha", "enc_beta", "enc_gamma"]
        assert [o.cache_hit for o in outcomes] == [False, False, False]
        assert {o.entry.identity["extraction_id"] for o in outcomes} == {manifest.extraction_id}
        assert {o.entry.patch_count for o in outcomes} == {manifest.patch_count}
        assert [o.entry.embedding_dim for o in outcomes] == [16, 8, 16]
        assert len({o.entry.feature_id for o in outcomes}) == 3
        assert tmp_dirs(processed_dir, manifest) == []
        for o, enc in zip(outcomes, encoders, strict=True):
            assert find_feature_cache(
                processed_dir, identity_for(
                    manifest, encoder_id=enc.encoder_id, preprocessing_fingerprint=enc.preprocessing.fingerprint()
                ),
                expected_patch_count=manifest.patch_count,
            ) is not None
            assert o.entry.feature_id == identity_for(
                manifest, encoder_id=enc.encoder_id, preprocessing_fingerprint=enc.preprocessing.fingerprint()
            ).feature_id()

    def test_multi_feature_ids_and_values_equal_single_path(self, slide_path, manifest, processed_dir, tmp_path):
        together = run_multi(manifest, slide_path, processed_dir, three_encoders())
        for k, enc in enumerate(three_encoders()):
            alone_dir = tmp_path / f"alone_{k}"
            alone_dir.mkdir()
            alone = run_multi(manifest, slide_path, alone_dir, [enc])[0]
            assert alone.entry.feature_id == together[k].entry.feature_id
            assert np.allclose(alone.entry.load_embeddings(), together[k].entry.load_embeddings(), atol=1e-5)

        # The resize_to=None encoder keeps the legacy extract_features body (no delegation).
        legacy_dir = tmp_path / "legacy"
        legacy_dir.mkdir()
        legacy = extract_features(
            slide_path=slide_path,
            current_slide_version=slide_file_version(slide_path),
            manifest=manifest,
            encoder=make_tiny_encoder(encoder_id="enc_gamma", embedding_dim=16, resize_to=None),
            processed_dir=legacy_dir,
            config=MULTI_CFG,
        )
        assert legacy.entry.feature_id == together[2].entry.feature_id
        assert np.allclose(legacy.entry.load_embeddings(), together[2].entry.load_embeddings(), atol=1e-5)


def feature_dirs(processed_dir, manifest):
    root = features_root(processed_dir, manifest.slide_id)
    return sorted(p.name for p in root.iterdir() if p.name.startswith("feat_")) if root.exists() else []


def cache_json(entry):
    return json.loads((entry.directory / FEATURE_MANIFEST).read_text())


def string_values(node):
    if isinstance(node, str):
        yield node
    elif isinstance(node, dict):
        for value in node.values():
            yield from string_values(value)
    elif isinstance(node, list):
        for value in node:
            yield from string_values(value)


class TestMultiSkipsAndFailures:
    def test_multi_skips_cached_encoder(self, slide_path, manifest, processed_dir):
        first = run_multi(manifest, slide_path, processed_dir, [torch_enc("enc_alpha", 16)])[0]
        mtimes = {
            name: (first.entry.directory / name).stat().st_mtime_ns
            for name in ("features.h5", FEATURE_MANIFEST)
        }
        outcomes = run_multi(manifest, slide_path, processed_dir, three_encoders())
        assert [o.cache_hit for o in outcomes] == [True, False, False]
        assert outcomes[0].entry.feature_id == first.entry.feature_id
        for name, mtime in mtimes.items():
            assert (first.entry.directory / name).stat().st_mtime_ns == mtime
        assert len(feature_dirs(processed_dir, manifest)) == 3

    def test_multi_all_hit_builds_no_loader(self, slide_path, manifest, processed_dir, monkeypatch):
        from wsi_ai.features import extractor

        run_multi(manifest, slide_path, processed_dir, three_encoders())
        built: list[int] = []

        def spy_loader(*args, **kwargs):
            built.append(1)
            raise AssertionError("no DataLoader may be built when every encoder hits")

        monkeypatch.setattr(extractor, "DataLoader", spy_loader)
        events: list[tuple[str, int, int]] = []
        outcomes = run_multi(
            manifest, slide_path, processed_dir, three_encoders(), progress=lambda *a: events.append(a)
        )
        assert built == []
        assert all(o.cache_hit for o in outcomes)
        n = manifest.patch_count
        assert events[-1] == ("cache_hit", n, n)

    def test_multi_failure_publishes_nothing(self, slide_path, manifest, processed_dir):
        encoders = [torch_enc("enc_alpha", 16), CountingEncoder(torch_enc("enc_beta", 8), fail_after=1)]
        with pytest.raises(RuntimeError, match="simulated crash"):
            run_multi(manifest, slide_path, processed_dir, encoders)
        assert feature_dirs(processed_dir, manifest) == []
        assert tmp_dirs(processed_dir, manifest) == []
        # Every per-feature lock is free again and a rerun without the failure succeeds.
        outcomes = run_multi(manifest, slide_path, processed_dir, [torch_enc("enc_alpha", 16), torch_enc("enc_beta", 8)])
        assert [o.cache_hit for o in outcomes] == [False, False]
        assert len(feature_dirs(processed_dir, manifest)) == 2

    def test_multi_finalize_failure_aborts_all(self, slide_path, manifest, processed_dir, monkeypatch):
        real_finalize = FeatureCacheWriter.finalize
        calls: list[int] = []

        def flaky_finalize(self, runtime):
            calls.append(1)
            if len(calls) == 2:
                raise FeatureCacheError("simulated finalize failure")
            return real_finalize(self, runtime)

        monkeypatch.setattr(FeatureCacheWriter, "finalize", flaky_finalize)
        with pytest.raises(FeatureCacheError, match="simulated finalize failure"):
            run_multi(manifest, slide_path, processed_dir, three_encoders())
        assert feature_dirs(processed_dir, manifest) == []
        assert tmp_dirs(processed_dir, manifest) == []
        monkeypatch.undo()
        outcomes = run_multi(manifest, slide_path, processed_dir, three_encoders())
        assert [o.cache_hit for o in outcomes] == [False, False, False]

    def test_multi_oom_split_is_per_encoder(self, slide_path, manifest, processed_dir, tmp_path):
        outcomes = run_multi(
            manifest, slide_path, processed_dir,
            [CountingEncoder(torch_enc("enc_alpha", 16), oom_above=2), torch_enc("enc_beta", 8)],
        )
        alpha, beta = (cache_json(o.entry)["runtime"] for o in outcomes)
        assert alpha["oom_events"] > 0
        assert alpha["smallest_batch_used"] < MULTI_CFG.batch_size
        assert beta["oom_events"] == 0
        assert beta["smallest_batch_used"] == MULTI_CFG.batch_size
        # The split never drops or reorders a patch: values equal an unsplit run.
        plain_dir = tmp_path / "plain"
        plain_dir.mkdir()
        plain = run_multi(manifest, slide_path, plain_dir, [torch_enc("enc_alpha", 16)])[0]
        assert np.allclose(plain.entry.load_embeddings(), outcomes[0].entry.load_embeddings(), atol=1e-5)

    def test_multi_oom_policy_fail_and_min_batch_raise(self, slide_path, manifest, processed_dir):
        encoders = [CountingEncoder(torch_enc("enc_alpha", 16), oom_above=0), torch_enc("enc_beta", 8)]
        with pytest.raises(ExtractionOOMError):
            run_multi(manifest, slide_path, processed_dir, encoders)
        assert feature_dirs(processed_dir, manifest) == []
        assert tmp_dirs(processed_dir, manifest) == []

    def test_multi_preprocess_oom_raises_without_split(self, slide_path, manifest, processed_dir, monkeypatch):
        from wsi_ai.features import extractor

        calls: list[int] = []

        def oom_preprocess(batch, config):
            calls.append(int(batch.shape[0]))
            raise torch.cuda.OutOfMemoryError("CUDA out of memory (simulated)")

        monkeypatch.setattr(extractor, "preprocess_uint8_batch", oom_preprocess)
        with pytest.raises(ExtractionOOMError, match="preprocessing"):
            run_multi(manifest, slide_path, processed_dir, three_encoders())
        assert len(calls) == 1  # no retry with a smaller batch
        assert feature_dirs(processed_dir, manifest) == []
        assert tmp_dirs(processed_dir, manifest) == []


class TestMultiBookkeeping:
    def test_multi_preprocess_once_per_fingerprint(self, slide_path, manifest, processed_dir, monkeypatch):
        from wsi_ai.features import extractor

        calls: list[str] = []
        real = extractor.preprocess_uint8_batch

        def spy(batch, config):
            calls.append(config.fingerprint())
            return real(batch, config)

        monkeypatch.setattr(extractor, "preprocess_uint8_batch", spy)
        encoders = three_encoders()
        run_multi(manifest, slide_path, processed_dir, encoders)
        batches = -(-manifest.patch_count // MULTI_CFG.batch_size)
        distinct = {enc.preprocessing.fingerprint() for enc in encoders}
        assert len(distinct) == 2
        assert len(calls) == batches * len(distinct)
        assert set(calls) == distinct

    def test_multi_progress_counts_patches_through_all_encoders(self, slide_path, manifest, processed_dir):
        events: list[tuple[str, int, int]] = []
        run_multi(manifest, slide_path, processed_dir, three_encoders(), progress=lambda *a: events.append(a))
        n = manifest.patch_count
        assert {name for name, _, _ in events} == {"feature_extraction"}
        assert events[0] == ("feature_extraction", 0, n)
        assert events[-1] == ("feature_extraction", n, n)
        done = [d for _, d, _ in events]
        assert done == sorted(done) and len(set(done)) == len(done)
        assert {t for _, _, t in events} == {n}

    def test_multi_rejects_legacy_pil_resize_spec(self, slide_path, manifest, processed_dir):
        legacy = make_tiny_encoder(encoder_id="enc_pil", resize_to=64)  # resize_backend None
        with pytest.raises(UnsupportedPreprocessingError):
            run_multi(manifest, slide_path, processed_dir, [torch_enc("enc_alpha", 16), legacy])
        assert feature_dirs(processed_dir, manifest) == []

    def test_multi_rejects_duplicate_encoder_ids(self, slide_path, manifest, processed_dir):
        with pytest.raises(ValueError, match="Duplicate encoder ids"):
            run_multi(manifest, slide_path, processed_dir, [torch_enc("enc_alpha", 16), torch_enc("enc_alpha", 8)])

    def test_multi_rejects_empty_encoders(self, slide_path, manifest, processed_dir):
        with pytest.raises(ValueError, match="at least one encoder"):
            run_multi(manifest, slide_path, processed_dir, [])

    def test_multi_runtime_block_per_encoder_and_pathless(self, slide_path, manifest, processed_dir, tmp_path):
        run_multi(manifest, slide_path, processed_dir, [torch_enc("enc_alpha", 16)])
        outcomes = run_multi(manifest, slide_path, processed_dir, three_encoders())
        fresh = [o for o in outcomes if not o.cache_hit]
        assert len(fresh) == 2
        n = manifest.patch_count
        pass_ids = set()
        for o in fresh:
            doc = cache_json(o.entry)
            runtime, encoder = doc["runtime"], doc["encoder"]
            for key in (
                "device", "precision", "batch_size", "num_workers", "prefetch_factor", "pin_memory",
                "oom_policy", "oom_events", "smallest_batch_used", "patch_count", "runtime_seconds",
                "patches_per_second", "main_process_wait_for_data_seconds", "encode_seconds",
                "peak_gpu_memory_allocated_bytes", "process_peak_rss_bytes", "software",
            ):
                assert key in runtime, key
            assert runtime["precision"] == "fp32" and runtime["patch_count"] == n
            assert runtime["peak_gpu_memory_allocated_bytes"] is None  # CPU pass
            info = runtime["multi_encoder_pass"]
            assert set(info) == {
                "pass_id", "written_encoder_ids", "cache_hit_encoder_ids", "shared_read", "rows_loaded",
                "preprocess_seconds",
            }
            assert info["written_encoder_ids"] == ["enc_beta", "enc_gamma"]
            assert info["cache_hit_encoder_ids"] == ["enc_alpha"]
            assert info["shared_read"] is True and info["rows_loaded"] == n
            pass_ids.add(info["pass_id"])
            for key in ("library", "library_model_name", "weights_revision", "license_id", "pooling"):
                assert key in encoder, key
            assert encoder["encoder_id"] == o.entry.identity["encoder_id"]
            for value in [*string_values(runtime), *string_values(encoder)]:
                assert str(tmp_path) not in value
                assert not value.startswith("/")
        assert len(pass_ids) == 1

    def test_extract_features_delegates_for_torch_backend(self, slide_path, manifest, processed_dir, monkeypatch):
        from wsi_ai.features import extractor

        seen: list[list[str]] = []
        real = extractor.extract_features_multi

        def spy(**kwargs):
            seen.append([e.encoder_id for e in kwargs["encoders"]])
            return real(**kwargs)

        monkeypatch.setattr(extractor, "extract_features_multi", spy)
        common = dict(
            slide_path=slide_path, current_slide_version=slide_file_version(slide_path),
            manifest=manifest, processed_dir=processed_dir, config=MULTI_CFG,
        )
        torch_outcome = extract_features(encoder=torch_enc("enc_alpha", 16), **common)
        assert seen == [["enc_alpha"]]
        assert not torch_outcome.cache_hit
        extract_features(encoder=make_tiny_encoder(encoder_id="enc_gamma", embedding_dim=16, resize_to=None), **common)
        extract_features(encoder=make_tiny_encoder(encoder_id="enc_pil", resize_to=64), **common)
        assert seen == [["enc_alpha"]]


class TestPrecisionAndRealData:
    @staticmethod
    def fake_encoder(device: str, auto_precision: str | None):
        from types import SimpleNamespace

        from wsi_ai.runtime.device import ResolvedDevice

        resolved = ResolvedDevice(requested=device, device=device, name="fake", total_memory_bytes=None)
        return SimpleNamespace(resolved_device=resolved, spec=SimpleNamespace(auto_precision=auto_precision))

    def test_effective_precision_rule(self, monkeypatch):
        from wsi_ai.features.extractor import effective_precision
        from wsi_ai.runtime.device import resolve_precision

        monkeypatch.setattr(torch.cuda, "is_bf16_supported", lambda *a, **k: True)
        auto = FeatureExtractionConfig(precision="auto")

        cuda_bf16 = self.fake_encoder("cuda:0", "bf16")
        assert effective_precision(cuda_bf16, auto) == "bf16"
        assert resolve_precision(effective_precision(cuda_bf16, auto), cuda_bf16.resolved_device)[1] == "bf16-autocast"
        # An explicit config precision overrides the spec preference.
        assert effective_precision(cuda_bf16, FeatureExtractionConfig(precision="fp32")) == "fp32"
        assert effective_precision(cuda_bf16, FeatureExtractionConfig(precision="fp16")) == "fp16"
        # No spec preference: the plain auto rule (fp16 autocast on CUDA).
        cuda_plain = self.fake_encoder("cuda:0", None)
        assert effective_precision(cuda_plain, auto) == "auto"
        assert resolve_precision(effective_precision(cuda_plain, auto), cuda_plain.resolved_device)[1] == "fp16-autocast"
        # CPU: the spec preference is ignored, so resolve_precision never sees a CUDA-only value.
        cpu_bf16 = self.fake_encoder("cpu", "bf16")
        assert effective_precision(cpu_bf16, auto) == "auto"
        assert resolve_precision(effective_precision(cpu_bf16, auto), cpu_bf16.resolved_device) == (None, "fp32")

    @requires_cuda
    def test_multi_cuda_extraction_records_per_encoder_precision(
        self, gpu_lease_free, slide_path, manifest, processed_dir
    ):
        import dataclasses

        full = make_tiny_encoder("cuda", 16, encoder_id="enc_alpha", resize_to=64, resize_backend="torch")
        half = make_tiny_encoder("cuda", 8, encoder_id="enc_beta", resize_to=64, resize_backend="torch")
        full.spec = dataclasses.replace(full.spec, auto_precision="fp32")
        cuda_cfg = FeatureExtractionConfig(batch_size=4, num_workers=0, device="cuda", precision="auto")
        outcomes = run_multi(manifest, slide_path, processed_dir, [full, half], config=cuda_cfg)
        runtimes = [cache_json(o.entry)["runtime"] for o in outcomes]
        assert [r["precision"] for r in runtimes] == ["fp32", "fp16-autocast"]
        assert all(isinstance(r["peak_gpu_memory_allocated_bytes"], int) for r in runtimes)
        assert all(r["device"]["device"].startswith("cuda") for r in runtimes)

    @requires_real_encoder
    def test_resnet_identity_via_multi_equals_pinned_cmu1_id(self, cmu1_manifest):
        from wsi_ai.features.encoder import EncoderConfig, load_encoder

        slide, manifest = cmu1_manifest
        processed = REPO_ROOT / "data" / "processed"
        features_dir = processed / manifest.slide_id / "features"
        pinned = "feat_4f087f39734f8c14"
        if not (features_dir / pinned / FEATURE_MANIFEST).is_file():
            pytest.skip("CMU-1 feature cache not present; a miss would write into data/processed")
        encoder = load_encoder(EncoderConfig("resnet50_trunc_imagenet", REAL_ENCODER_WEIGHTS_DIR), "cpu")
        before = sorted(p.name for p in features_dir.iterdir())
        events: list[tuple[str, int, int]] = []
        outcomes = extract_features_multi(
            slide_path=slide,
            current_slide_version=slide_file_version(slide),
            manifest=manifest,
            encoders=[encoder],
            processed_dir=processed,
            config=FeatureExtractionConfig(batch_size=8, num_workers=0, device="cpu"),
            progress=lambda *a: events.append(a),
        )
        assert [o.cache_hit for o in outcomes] == [True]
        assert outcomes[0].entry.feature_id == pinned
        assert events == [("cache_hit", manifest.patch_count, manifest.patch_count)]
        assert sorted(p.name for p in features_dir.iterdir()) == before
