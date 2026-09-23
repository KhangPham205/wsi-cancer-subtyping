"""Encoder preprocessing/outputs and the streaming manifest patch dataset."""

from __future__ import annotations

import pickle

import pytest
import torch
from conftest import REAL_ENCODER_WEIGHTS_DIR, requires_cuda, requires_real_encoder
from PIL import Image
from torch.utils.data import DataLoader
from wsi_ai.features.encoder import (
    EncoderConfig,
    EncoderUnavailableError,
    load_encoder,
    preprocess_patch,
)
from wsi_ai.features.encoder_specs import (
    DEFAULT_ENCODER_ID,
    IMAGENET_MEAN,
    IMAGENET_STD,
    PreprocessingConfig,
    UnknownEncoderError,
    encoder_availability,
    get_encoder_spec,
)
from wsi_ai.features.patch_dataset import ManifestPatchDataset
from wsi_ai.imaging.patch_extraction import PatchExtractionConfig, read_patch

PRE = PreprocessingConfig(resize_to=None, interpolation="bilinear", mean=IMAGENET_MEAN, std=IMAGENET_STD)


class TestPreprocessing:
    def test_shape_dtype_and_normalization(self):
        img = Image.new("RGB", (256, 128), (255, 0, 128))
        t = preprocess_patch(img, PRE)
        assert t.shape == (3, 128, 256) and t.dtype == torch.float32
        expected = [(1.0 - IMAGENET_MEAN[0]) / IMAGENET_STD[0], (0.0 - IMAGENET_MEAN[1]) / IMAGENET_STD[1]]
        assert t[0, 0, 0].item() == pytest.approx(expected[0], rel=1e-5)
        assert t[1, 5, 5].item() == pytest.approx(expected[1], rel=1e-5)

    def test_resize_and_rgba(self):
        cfg = PreprocessingConfig(resize_to=64, interpolation="bilinear", mean=IMAGENET_MEAN, std=IMAGENET_STD)
        t = preprocess_patch(Image.new("RGBA", (256, 256), (10, 20, 30, 255)), cfg)
        assert t.shape == (3, 64, 64)

    def test_fingerprint_changes_with_config(self):
        other = PreprocessingConfig(resize_to=224, interpolation="bilinear", mean=IMAGENET_MEAN, std=IMAGENET_STD)
        assert PRE.fingerprint() != other.fingerprint()


class TestEncoderInterface:
    def test_tiny_encoder_batch(self, tiny_encoder):
        batch = torch.randn(5, 3, 64, 64)
        out = tiny_encoder.encode_batch(batch)
        assert out.shape == (5, tiny_encoder.embedding_dim) and out.dtype == torch.float32
        assert not tiny_encoder.module.training
        assert all(not p.requires_grad for p in tiny_encoder.module.parameters())
        assert torch.equal(out, tiny_encoder.encode_batch(batch))  # deterministic

    def test_rejects_bad_batch(self, tiny_encoder):
        with pytest.raises(ValueError):
            tiny_encoder.encode_batch(torch.randn(3, 64, 64))

    def test_missing_weights_are_reported_not_downloaded(self, tmp_path):
        with pytest.raises(EncoderUnavailableError, match="not installed"):
            load_encoder(EncoderConfig(DEFAULT_ENCODER_ID, tmp_path), "cpu")
        assert not any(tmp_path.iterdir())  # nothing was fetched

    def test_corrupt_weights_fail_checksum(self, tmp_path):
        spec = get_encoder_spec(DEFAULT_ENCODER_ID)
        path = tmp_path / spec.encoder_id / spec.weights_filename
        path.parent.mkdir(parents=True)
        path.write_bytes(b"not the real weights")
        assert encoder_availability(spec, tmp_path)["available"] is False
        with pytest.raises(EncoderUnavailableError, match="checksum"):
            load_encoder(EncoderConfig(DEFAULT_ENCODER_ID, tmp_path), "cpu")

    def test_unknown_encoder(self, tmp_path):
        with pytest.raises(UnknownEncoderError):
            load_encoder(EncoderConfig("uni_v1", tmp_path), "cpu")

    def test_spec_is_labelled_as_imagenet_baseline(self):
        spec = get_encoder_spec(DEFAULT_ENCODER_ID)
        assert spec.category == "ImageNet-pretrained engineering baseline"
        assert spec.pretraining_domain == "natural_images"


@requires_real_encoder
class TestRealResNetEncoder:
    def test_cpu_output(self):
        enc = load_encoder(EncoderConfig(DEFAULT_ENCODER_ID, REAL_ENCODER_WEIGHTS_DIR), "cpu")
        batch = torch.stack([preprocess_patch(Image.new("RGB", (256, 256), (200, 100, 150)), enc.preprocessing)] * 2)
        out = enc.encode_batch(batch)
        assert out.shape == (2, 1024)
        assert torch.isfinite(out).all()
        assert torch.allclose(out[0], out[1])
        assert enc.weights_sha256.startswith("0676ba61")

    @requires_cuda
    def test_cuda_fp16_matches_fp32(self):
        enc = load_encoder(EncoderConfig(DEFAULT_ENCODER_ID, REAL_ENCODER_WEIGHTS_DIR), "cuda")
        torch.manual_seed(0)
        batch = torch.randn(4, 3, 256, 256)
        fp32 = enc.encode_batch(batch).cpu()
        fp16 = enc.encode_batch(batch, torch.float16).cpu()
        assert fp32.shape == (4, 1024)
        cos = torch.nn.functional.cosine_similarity(fp32, fp16, dim=1)
        assert (cos > 0.999).all()


class TestManifestPatchDataset:
    def test_items_match_phase2_read_patch(self, manifest, slide_path):
        import openslide

        ds = ManifestPatchDataset(slide_path, manifest, PRE)
        assert len(ds) == manifest.patch_count
        osr = openslide.OpenSlide(str(slide_path))
        try:
            for row in (0, 7, 15):
                expected = read_patch(osr, manifest.patch_record(row), PatchExtractionConfig(256, 256))
                tensor, idx = ds[row]
                assert idx == row
                assert torch.equal(tensor, preprocess_patch(expected, PRE))
        finally:
            osr.close()
            ds.close()

    def test_handle_is_lazy_and_not_pickled(self, manifest, slide_path):
        ds = ManifestPatchDataset(slide_path, manifest, PRE)
        assert ds._osr is None
        ds[0]
        assert ds._osr is not None
        clone = pickle.loads(pickle.dumps(ds))
        assert clone._osr is None and clone._pid is None
        ds.close()

    def test_multiworker_loader_preserves_order_and_pixels(self, manifest, slide_path):
        ds = ManifestPatchDataset(slide_path, manifest, PRE)
        serial = [(t.clone(), i) for t, i in (ds[k] for k in range(len(ds)))]
        loader = DataLoader(ds, batch_size=3, num_workers=2, shuffle=False)
        rows: list[int] = []
        tensors = []
        for batch, idx in loader:
            rows.extend(idx.tolist())
            tensors.extend(batch)
        assert rows == list(range(manifest.patch_count))
        assert all(torch.equal(a, b[0]) for a, b in zip(tensors, serial, strict=True))
        ds.close()

    def test_subset_indices(self, manifest, slide_path):
        ds = ManifestPatchDataset(slide_path, manifest, PRE, indices=[3, 9])
        assert len(ds) == 2 and ds[1][1] == 9
        ds.close()
