"""Shared fixtures for wsi_ai tests.

Everything here is SYNTHETIC: a small pyramidal TIFF with random texture, a
tiny randomly initialized CNN encoder, and synthetic feature caches. These
fixtures verify software behavior (I/O, alignment, caching, training loop,
contracts); they say nothing about cancer-classification performance.
"""

from __future__ import annotations

import os
from pathlib import Path

import numpy as np
import pytest
from wsi_ai.imaging.patch_extraction import ExtractionResolutionMode, PatchExtractionConfig
from wsi_ai.imaging.patch_manifest import (
    compute_extraction_id,
    load_patch_manifest,
    write_patch_manifest,
)
from wsi_ai.imaging.patch_sampling import PatchGridConfig, generate_patch_grid
from wsi_ai.slide_identity import compute_slide_id, slide_file_version

REPO_ROOT = Path(__file__).resolve().parents[3]
REAL_ENCODER_WEIGHTS_DIR = Path(
    os.environ.get("WSI_TEST_ENCODER_WEIGHTS_DIR", REPO_ROOT / "data" / "models" / "encoders")
)


def make_textured_tiff(path: Path, base: int = 1024, levels: int = 2, seed: int = 0) -> Path:
    """Pyramidal RGB TIFF with blocky random texture (distinct patch content)."""
    import tifffile

    rng = np.random.default_rng(seed)
    blocks = rng.integers(0, 256, size=(base // 32, base // 32, 3), dtype=np.uint8)
    arr = np.kron(blocks, np.ones((32, 32, 1), dtype=np.uint8))
    noise = rng.integers(0, 24, size=arr.shape, dtype=np.uint8)
    arr = np.clip(arr.astype(np.int16) + noise, 0, 255).astype(np.uint8)
    with tifffile.TiffWriter(str(path)) as tif:
        tif.write(arr, photometric="rgb", tile=(256, 256))
        for i in range(1, levels):
            f = 2 ** i
            tif.write(arr[::f, ::f, :], photometric="rgb", tile=(256, 256), subfiletype=1)
    return path


def build_manifest(
    slide_path: Path,
    data_dir: Path,
    processed_dir: Path,
    *,
    output_size: int = 256,
    native_level: int = 0,
    stride: int | None = None,
):
    """Run the Phase 2 grid on a slide and persist a manifest (no tissue mask)."""
    import openslide

    slide_id = compute_slide_id(slide_path.relative_to(data_dir))
    config = PatchExtractionConfig(
        output_width=output_size,
        output_height=output_size,
        resolution_mode=ExtractionResolutionMode.NATIVE_LEVEL,
        native_level=native_level,
        stride_x=stride,
        stride_y=stride,
    )
    osr = openslide.OpenSlide(str(slide_path))
    try:
        w, h = osr.dimensions
        downsamples = [float(d) for d in osr.level_downsamples]
    finally:
        osr.close()
    result = generate_patch_grid(PatchGridConfig(extraction=config), w, h, downsamples)
    extraction_id = compute_extraction_id(slide_id, config, None, None)
    out = write_patch_manifest(
        processed_dir / slide_id / extraction_id,
        slide_id=slide_id,
        slide_version=slide_file_version(slide_path),
        slide_width=w,
        slide_height=h,
        extraction_id=extraction_id,
        tissue_mask_id=None,
        config=config,
        result=result,
    )
    return load_patch_manifest(out)


def make_tiny_encoder(device: str = "cpu", embedding_dim: int = 16):
    """Randomly initialized CNN wrapped in the production ``Encoder`` class."""
    import torch
    from torch import nn
    from wsi_ai.features.encoder import Encoder
    from wsi_ai.features.encoder_specs import (
        IMAGENET_MEAN,
        IMAGENET_STD,
        EncoderSpec,
        PreprocessingConfig,
    )
    from wsi_ai.runtime.device import resolve_device

    torch.manual_seed(0)
    module = nn.Sequential(
        nn.Conv2d(3, embedding_dim, kernel_size=3, stride=4),
        nn.ReLU(),
        nn.AdaptiveAvgPool2d(1),
        nn.Flatten(),
    )
    spec = EncoderSpec(
        encoder_id="test_tiny_cnn",
        encoder_version="0.0.1",
        display_name="Synthetic test CNN",
        category="synthetic test fixture",
        pretraining_domain="none",
        architecture="conv3x3-relu-gap",
        embedding_dim=embedding_dim,
        weights_filename="none",
        weights_url=None,
        weights_sha256_prefix=None,
        license="n/a",
        source="tests",
        preprocessing=PreprocessingConfig(
            resize_to=64, interpolation="bilinear", mean=IMAGENET_MEAN, std=IMAGENET_STD
        ),
    )
    return Encoder(spec, module, resolve_device(device), weights_sha256="synthetic-test-weights")


def real_encoder_available() -> bool:
    from wsi_ai.features.encoder_specs import (
        DEFAULT_ENCODER_ID,
        encoder_availability,
        get_encoder_spec,
    )

    return encoder_availability(get_encoder_spec(DEFAULT_ENCODER_ID), REAL_ENCODER_WEIGHTS_DIR)["available"]


requires_real_encoder = pytest.mark.skipif(
    not real_encoder_available(),
    reason="ResNet-50 ImageNet weights not installed (python -m wsi_ai.features.weights download ...)",
)


def _cuda_available() -> bool:
    try:
        import torch

        return torch.cuda.is_available()
    except ImportError:
        return False


requires_cuda = pytest.mark.skipif(not _cuda_available(), reason="CUDA not available")


@pytest.fixture
def data_dir(tmp_path: Path) -> Path:
    d = tmp_path / "raw"
    d.mkdir()
    return d


@pytest.fixture
def processed_dir(tmp_path: Path) -> Path:
    d = tmp_path / "processed"
    d.mkdir()
    return d


@pytest.fixture
def slide_path(data_dir: Path) -> Path:
    return make_textured_tiff(data_dir / "sample.tif")


@pytest.fixture
def manifest(slide_path: Path, data_dir: Path, processed_dir: Path):
    return build_manifest(slide_path, data_dir, processed_dir)


@pytest.fixture
def tiny_encoder():
    return make_tiny_encoder()


# ------------------------------------------------------------ test isolation (D-04)
@pytest.fixture(autouse=True)
def _isolate_wsi_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep every test away from the developer's real runtime state.

    No test may touch the real ``data/jobs/gpu.lock*``, ``data/eval_locks/``, split
    files or experiment run directories, and none may reach a running Ollama
    server (port 9 is the closed "discard" port). The same fixture lives in the
    three pytest suites (``src/ai``, ``src/backend``, ``experiments``); later phases
    (07-01 adds ``WSI_PROCESSED_DIR`` and ``WSI_MODELS_DIR``) extend it in place.
    ``WSI_EXPERIMENTS_RUNS_DIR`` is ``tmp_path`` itself so a relative
    ``output_dir: runs`` inside a test's own tmp tree stays an allowed run dir.
    11-03 adds ``WSI_KNOWLEDGE_DATA_DIR`` and ``WSI_INDEXES_DIR`` (the knowledge
    store and the RAG indexes); ``WSI_KNOWLEDGE_DIR`` stays unset so tests read the
    committed ``knowledge/`` registry, which ``_real_knowledge_state_unchanged``
    guards.
    """
    monkeypatch.setenv("WSI_OLLAMA_HOST", "http://127.0.0.1:9")
    monkeypatch.setenv("WSI_JOBS_DIR", str(tmp_path / "jobs"))
    monkeypatch.setenv("WSI_EVAL_LOCKS_DIR", str(tmp_path / "eval_locks"))
    monkeypatch.setenv("WSI_SPLITS_DIR", str(tmp_path / "splits"))
    monkeypatch.setenv("WSI_EXPERIMENTS_RUNS_DIR", str(tmp_path))
    monkeypatch.setenv("WSI_KNOWLEDGE_DATA_DIR", str(tmp_path / "knowledge_data"))
    monkeypatch.setenv("WSI_INDEXES_DIR", str(tmp_path / "indexes_rag"))


def _knowledge_state_snapshot() -> dict[str, tuple[int, int]]:
    """``{repo-relative path: (size, mtime_ns)}`` for the real knowledge state (R-40)."""
    snapshot: dict[str, tuple[int, int]] = {}
    for root in (REPO_ROOT / "data" / "knowledge", REPO_ROOT / "data" / "indexes" / "rag"):
        if not root.is_dir():
            continue
        for path in root.rglob("*"):
            if path.is_file() or path.is_symlink():
                stat = path.lstat()
                snapshot[path.relative_to(REPO_ROOT).as_posix()] = (stat.st_size, stat.st_mtime_ns)
    lock = REPO_ROOT / "knowledge" / "sources.lock.yaml"
    if lock.is_file():
        stat = lock.stat()
        snapshot[lock.relative_to(REPO_ROOT).as_posix()] = (stat.st_size, stat.st_mtime_ns)
    return snapshot


@pytest.fixture(scope="session", autouse=True)
def _real_knowledge_state_unchanged():
    """Fail the run if any test changed the real knowledge store, indexes or lock (R-40, D-43)."""
    before = _knowledge_state_snapshot()
    yield
    after = _knowledge_state_snapshot()
    changed = sorted(k for k in before.keys() | after.keys() if before.get(k) != after.get(k))
    if changed:
        raise AssertionError(f"tests changed the real knowledge state: {', '.join(changed)}")
