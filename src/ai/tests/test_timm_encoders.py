"""timm encoder loading (offline), device-side uint8 preprocessing and the real-weight guard tests.

The synthetic tests build a random-init ``convnextv2_atto`` and save it as a local safetensors file; they
verify software behaviour (strict offline load, shapes, no network), not embedding quality. The real-weight
tests are skip-guarded and are run by the 08-01 verification plan once the ConvNeXtV2 licence is accepted.
"""

from __future__ import annotations

import dataclasses
import importlib.metadata
import json
import os
import socket
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
import torch
from conftest import (
    DUAL_ENCODER_IDS,
    REAL_ENCODER_WEIGHTS_DIR,
    make_tiny_encoder,
    requires_cuda,
    requires_dual_weights,
    requires_timm,
)
from PIL import Image
from wsi_ai.features.encoder import (
    EncoderConfig,
    EncoderUnavailableError,
    UnsupportedPreprocessingError,
    load_encoder,
    preprocess_patch,
    preprocess_uint8_batch,
)
from wsi_ai.features.encoder_specs import (
    DUAL_PATH_PREPROCESSING,
    ENCODER_SPECS,
    IMAGENET_MEAN,
    IMAGENET_STD,
    EncoderSpec,
    PreprocessingConfig,
    file_sha256,
    get_encoder_spec,
)
from wsi_ai.features.extractor import software_versions
from wsi_ai.features.patch_dataset import ManifestPatchDataset

GOLDEN_PATH = Path(__file__).parent / "data" / "encoder_golden.json"
GOLDEN_RECIPE = (
    "torch.Generator().manual_seed(1234); torch.randint(0, 256, (2, 3, 256, 256), dtype=uint8); "
    "preprocess_uint8_batch (DUAL_PATH_PREPROCESSING); CPU fp32 forward"
)
RESNET_PRE = PreprocessingConfig(resize_to=None, interpolation="bilinear", mean=IMAGENET_MEAN, std=IMAGENET_STD)

SYNTHETIC_ID = "synthetic_atto"
ATTO_DIM = 320


def _write_atto_weights(weights_dir: Path) -> Path:
    import timm
    from safetensors.torch import save_file

    torch.manual_seed(7)
    model = timm.create_model("convnextv2_atto", pretrained=False)
    out = weights_dir / SYNTHETIC_ID / "model.safetensors"
    out.parent.mkdir(parents=True)
    save_file({k: v.contiguous() for k, v in model.state_dict().items()}, str(out))
    return out


def _synthetic_spec(weights_file: Path, **overrides) -> EncoderSpec:
    base = dict(
        encoder_id=SYNTHETIC_ID,
        encoder_version="0.0.1",
        display_name="Synthetic ConvNeXtV2-atto",
        category="synthetic test fixture",
        pretraining_domain="none",
        architecture="timm convnextv2_atto random init",
        embedding_dim=ATTO_DIM,
        weights_filename="model.safetensors",
        weights_url=None,
        weights_sha256_prefix=file_sha256(weights_file),
        license="n/a (synthetic)",
        source="tests",
        preprocessing=DUAL_PATH_PREPROCESSING,
        library="timm",
        library_model_name="convnextv2_atto",
        license_id="synthetic",
        license_requires_acceptance=False,
        pooling="gap_prelogits",
    )
    base.update(overrides)
    return EncoderSpec(**base)


def _block_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def _refuse(*_args, **_kwargs):
        raise AssertionError("network access attempted during an offline encoder load")

    monkeypatch.setattr(socket.socket, "connect", _refuse)
    monkeypatch.setattr(socket, "create_connection", _refuse)


@requires_timm
def test_timm_offline_load_from_local_safetensors(tmp_path, monkeypatch):
    weights = _write_atto_weights(tmp_path)
    monkeypatch.setitem(ENCODER_SPECS, SYNTHETIC_ID, _synthetic_spec(weights))
    _block_network(monkeypatch)

    encoder = load_encoder(EncoderConfig(SYNTHETIC_ID, tmp_path), "cpu")

    generator = torch.Generator().manual_seed(1234)
    batch = torch.randint(0, 256, (2, 3, 256, 256), dtype=torch.uint8, generator=generator)
    pre = preprocess_uint8_batch(batch, encoder.preprocessing)
    assert pre.shape == (2, 3, 224, 224)
    out = encoder.encode_batch(pre)

    assert out.shape == (2, ATTO_DIM)
    assert torch.isfinite(out).all()
    assert encoder.weights_sha256 == file_sha256(weights)


@requires_timm
def test_unknown_pooling_rejected(tmp_path, monkeypatch):
    weights = _write_atto_weights(tmp_path)
    spec = dataclasses.replace(_synthetic_spec(weights), pooling="cls_token")
    monkeypatch.setitem(ENCODER_SPECS, SYNTHETIC_ID, spec)
    _block_network(monkeypatch)

    with pytest.raises(EncoderUnavailableError, match="pooling"):
        load_encoder(EncoderConfig(SYNTHETIC_ID, tmp_path), "cpu")


# --------------------------------------------------------------------------- preprocessing (D-08, D-09)
def _random_uint8(batch: int, size: int, seed: int = 0) -> torch.Tensor:
    generator = torch.Generator().manual_seed(seed)
    return torch.randint(0, 256, (batch, 3, size, size), dtype=torch.uint8, generator=generator)


def _pil_from_chw(chw: torch.Tensor) -> Image.Image:
    return Image.fromarray(chw.permute(1, 2, 0).contiguous().numpy(), mode="RGB")


def _denormalise(x: torch.Tensor, config: PreprocessingConfig) -> torch.Tensor:
    mean = torch.tensor(config.mean).view(-1, 1, 1)
    std = torch.tensor(config.std).view(-1, 1, 1)
    return x * std + mean


def test_uint8_preprocess_matches_preprocess_patch_cpu():
    batch = _random_uint8(3, 64)
    expected = torch.stack([preprocess_patch(_pil_from_chw(b), RESNET_PRE) for b in batch])
    actual = preprocess_uint8_batch(batch, RESNET_PRE)
    assert actual.dtype == torch.float32
    assert torch.allclose(actual, expected, atol=1e-6)


def test_uint8_preprocess_resize_224_shape_and_range():
    out = preprocess_uint8_batch(_random_uint8(2, 256), DUAL_PATH_PREPROCESSING)
    assert out.shape == (2, 3, 224, 224)
    assert torch.isfinite(out).all()
    pixels = _denormalise(out, DUAL_PATH_PREPROCESSING)
    assert float(pixels.min()) >= -1e-5 and float(pixels.max()) <= 1.0 + 1e-5


def test_uint8_preprocess_rejects_non_uint8_or_bad_shape():
    with pytest.raises(ValueError):
        preprocess_uint8_batch(torch.zeros(1, 3, 8, 8), RESNET_PRE)
    with pytest.raises(ValueError):
        preprocess_uint8_batch(torch.zeros(3, 8, 8, dtype=torch.uint8), RESNET_PRE)


def test_torch_backend_preprocess_patch_uses_uint8_path():
    chw = _random_uint8(1, 256, seed=3)[0]
    via_patch = preprocess_patch(_pil_from_chw(chw), DUAL_PATH_PREPROCESSING)
    via_batch = preprocess_uint8_batch(chw.unsqueeze(0), DUAL_PATH_PREPROCESSING)[0]
    assert via_patch.shape == (3, 224, 224)
    assert torch.equal(via_patch, via_batch)


def test_pil_vs_torch_resize_sanity():
    """Pitfall 2: the legacy PIL bicubic resize and the torch antialiased one agree to 1e-2 on the 0-1 scale."""
    rng = np.random.default_rng(5)
    blocks = rng.integers(0, 256, size=(8, 8, 3), dtype=np.uint8)
    arr = np.kron(blocks, np.ones((32, 32, 1), dtype=np.uint8))
    image = Image.fromarray(arr, mode="RGB")
    pil_config = PreprocessingConfig(resize_to=224, interpolation="bicubic", mean=IMAGENET_MEAN, std=IMAGENET_STD)
    pil_out = _denormalise(preprocess_patch(image, pil_config), pil_config)
    torch_out = _denormalise(preprocess_patch(image, DUAL_PATH_PREPROCESSING), DUAL_PATH_PREPROCESSING)
    assert float((pil_out - torch_out).abs().max()) <= 1e-2


def test_legacy_pil_resize_rejected_on_uint8_path():
    config = PreprocessingConfig(resize_to=64, interpolation="bilinear", mean=IMAGENET_MEAN, std=IMAGENET_STD)
    with pytest.raises(UnsupportedPreprocessingError):
        preprocess_uint8_batch(_random_uint8(1, 128), config)
    assert issubclass(UnsupportedPreprocessingError, EncoderUnavailableError)


def test_make_tiny_encoder_keywords():
    default = make_tiny_encoder()
    assert default.encoder_id == "test_tiny_cnn"
    assert default.weights_sha256 == "synthetic-test-weights"
    pre = default.preprocessing
    assert (pre.resize_to, pre.interpolation, pre.resize_backend, pre.antialias) == (64, "bilinear", None, None)

    custom = make_tiny_encoder(encoder_id="x", resize_to=32, resize_backend="torch", weights_sha256="abc")
    assert (custom.encoder_id, custom.weights_sha256) == ("x", "abc")
    assert custom.preprocessing.resize_backend == "torch" and custom.preprocessing.antialias is True
    out = custom.encode_batch(preprocess_uint8_batch(_random_uint8(2, 64), custom.preprocessing))
    assert out.shape == (2, 16)

    no_resize = make_tiny_encoder(resize_to=None)
    assert no_resize.preprocessing.resize_to is None


# --------------------------------------------------------------------------- imports and offline flags (D-10, D-11)
def _clean_env() -> dict[str, str]:
    return {k: v for k, v in os.environ.items() if not k.startswith("HF_HUB")}


def _run_python(code: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-I", "-c", code], capture_output=True, text=True, env=_clean_env(), timeout=180
    )


def test_encoder_module_import_does_not_import_timm():
    result = _run_python(
        "import sys, wsi_ai.features.encoder;"
        "assert 'timm' not in sys.modules, 'timm imported';"
        "assert 'huggingface_hub' not in sys.modules, 'huggingface_hub imported'"
    )
    assert result.returncode == 0, result.stderr


@requires_timm
def test_timm_backbones_sets_offline_before_import():
    result = _run_python(
        "import os, wsi_ai.features.timm_backbones;"
        "import huggingface_hub;"
        "from huggingface_hub import constants;"
        "assert constants.HF_HUB_OFFLINE, 'huggingface_hub is not offline';"
        "assert os.environ['HF_HUB_DISABLE_TELEMETRY'] == '1'"
    )
    assert result.returncode == 0, result.stderr


def test_software_versions_reports_timm_and_safetensors():
    versions = software_versions()
    assert versions["timm"] == importlib.metadata.version("timm")
    assert versions["safetensors"] == importlib.metadata.version("safetensors")


def test_software_versions_none_when_package_absent(monkeypatch):
    real_version = importlib.metadata.version

    def fake_version(name: str) -> str:
        if name in ("timm", "safetensors"):
            raise importlib.metadata.PackageNotFoundError(name)
        return real_version(name)

    monkeypatch.setattr(importlib.metadata, "version", fake_version)
    versions = software_versions()
    assert versions["timm"] is None and versions["safetensors"] is None


def test_software_versions_does_not_import_timm():
    result = _run_python(
        "import sys;"
        "from wsi_ai.features.extractor import software_versions;"
        "software_versions();"
        "assert 'timm' not in sys.modules and 'safetensors' not in sys.modules"
    )
    assert result.returncode == 0, result.stderr


# --------------------------------------------------------------------------- real weights (run by 08-01 after licence acceptance)
def _load_real(encoder_id: str, device: str = "cpu"):
    return load_encoder(EncoderConfig(encoder_id, REAL_ENCODER_WEIGHTS_DIR), device)


@requires_dual_weights
@requires_timm
def test_real_dual_encoders_output_768_offline(monkeypatch):
    _block_network(monkeypatch)
    batch = _random_uint8(2, 256, seed=11)
    for encoder_id in DUAL_ENCODER_IDS:
        encoder = _load_real(encoder_id)
        out = encoder.encode_batch(preprocess_uint8_batch(batch, encoder.preprocessing))
        assert out.shape == (2, 768) and torch.isfinite(out).all()


@requires_dual_weights
@requires_timm
def test_golden_embeddings():
    """D-13 recipe: fixed uint8 batch -> preprocess_uint8_batch -> CPU fp32 forward; summary stats per encoder."""
    import timm

    batch = _random_uint8(2, 256, seed=1234)
    entries: dict[str, dict] = {}
    for encoder_id in DUAL_ENCODER_IDS:
        encoder = _load_real(encoder_id)
        out = encoder.encode_batch(preprocess_uint8_batch(batch, encoder.preprocessing)).cpu()
        entries[encoder_id] = {
            "weights_sha256": encoder.weights_sha256,
            "timm_version": timm.__version__,
            "torch_version": torch.__version__,
            "recipe": GOLDEN_RECIPE,
            "row_l2": [float(v) for v in out.norm(dim=1)],
            "row_sum": [float(v) for v in out.sum(dim=1)],
            "row0_first8": [float(v) for v in out[0, :8]],
        }
    if os.environ.get("WSI_TEST_WRITE_GOLDEN") == "1":
        GOLDEN_PATH.parent.mkdir(parents=True, exist_ok=True)
        GOLDEN_PATH.write_text(json.dumps(entries, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        return
    if not GOLDEN_PATH.is_file():
        pytest.fail("golden file missing; run once with WSI_TEST_WRITE_GOLDEN=1")
    golden = json.loads(GOLDEN_PATH.read_text(encoding="utf-8"))
    for encoder_id, entry in entries.items():
        expected = golden[encoder_id]
        assert entry["weights_sha256"] == expected["weights_sha256"]
        for key in ("row_l2", "row_sum", "row0_first8"):
            np.testing.assert_allclose(entry[key], expected[key], atol=1e-4, rtol=1e-4, err_msg=f"{encoder_id}.{key}")


_AUTOCAST_DTYPES = {"fp16": torch.float16, "bf16": torch.bfloat16, "fp32": None}
PRECISION_ROWS = 256


def _cmu1_uint8(cmu1_manifest, rows: int) -> torch.Tensor:
    slide, manifest = cmu1_manifest
    indices = np.unique(np.linspace(0, manifest.patch_count - 1, rows).astype(np.int64))
    dataset = ManifestPatchDataset(slide, manifest, indices=indices, raw=True)
    try:
        return torch.stack([dataset[i][0] for i in range(len(dataset))])
    finally:
        dataset.close()


@requires_cuda
@requires_dual_weights
@requires_timm
def test_fp16_matches_fp32_on_real_cmu1_patches(cmu1_manifest, gpu_lease_free):
    raw = _cmu1_uint8(cmu1_manifest, PRECISION_ROWS)
    assert raw.shape[0] >= PRECISION_ROWS
    for encoder_id in DUAL_ENCODER_IDS:
        spec = get_encoder_spec(encoder_id)
        dtype = _AUTOCAST_DTYPES[spec.auto_precision or "fp16"]
        encoder = _load_real(encoder_id, "cuda")
        try:
            cosines = []
            for start in range(0, raw.shape[0], 32):
                pre = preprocess_uint8_batch(raw[start : start + 32].to(encoder.device), encoder.preprocessing)
                full = encoder.encode_batch(pre)
                reduced = encoder.encode_batch(pre, dtype)
                cosines.append(torch.nn.functional.cosine_similarity(full, reduced, dim=1).cpu())
            all_cosines = torch.cat(cosines)
            print(
                f"[precision] {encoder_id} {spec.auto_precision or 'fp16'}-vs-fp32 rows={all_cosines.numel()} "
                f"min_cos={float(all_cosines.min()):.6f} mean_cos={float(all_cosines.mean()):.6f}"
            )
            assert float(all_cosines.min()) >= 0.999, encoder_id
        finally:
            del encoder
            torch.cuda.empty_cache()


@requires_cuda
def test_gpu_resize_matches_cpu_resize(cmu1_manifest, gpu_lease_free):
    raw = _cmu1_uint8(cmu1_manifest, 16)
    cpu = preprocess_uint8_batch(raw, DUAL_PATH_PREPROCESSING)
    gpu = preprocess_uint8_batch(raw.to("cuda"), DUAL_PATH_PREPROCESSING).cpu()
    torch.cuda.empty_cache()
    assert torch.allclose(cpu, gpu, atol=1e-4)
