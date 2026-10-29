"""Shared fixtures for wsi_ai tests.

Everything here is SYNTHETIC: a small pyramidal TIFF with random texture, a
tiny randomly initialized CNN encoder, and synthetic feature caches. These
fixtures verify software behavior (I/O, alignment, caching, training loop,
contracts); they say nothing about cancer-classification performance.
"""

from __future__ import annotations

import importlib.util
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
from wsi_ai.runtime.gpu_lease import read_holder
from wsi_ai.runtime.paths import gpu_lock_path
from wsi_ai.slide_identity import compute_slide_id, slide_file_version

REPO_ROOT = Path(__file__).resolve().parents[3]
REAL_ENCODER_WEIGHTS_DIR = Path(
    os.environ.get("WSI_TEST_ENCODER_WEIGHTS_DIR", REPO_ROOT / "data" / "models" / "encoders")
)
# Captured at import, BEFORE the autouse ``_isolate_wsi_env`` fixture points WSI_JOBS_DIR at a tmp dir:
# real-CUDA tests read the holder of the REAL lock (never acquire it) and skip when a job holds the GPU.
REAL_GPU_LOCK_PATH = gpu_lock_path()
DUAL_ENCODER_IDS = ("convnextv2_tiny_in22k_imagenet", "swin_tiny_in22k_imagenet")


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


def make_tiny_encoder(
    device: str = "cpu",
    embedding_dim: int = 16,
    *,
    encoder_id: str = "test_tiny_cnn",
    resize_to: int | None = 64,
    resize_backend: str | None = None,
    weights_sha256: str = "synthetic-test-weights",
):
    """Randomly initialized CNN wrapped in the production ``Encoder`` class.

    ``resize_backend="torch"`` builds a valid torch-backend config (bilinear, antialiased) so the
    device-side ``preprocess_uint8_batch`` path can be exercised; ``resize_to=None`` means no resize.
    """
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

    if resize_backend == "torch":
        preprocessing = PreprocessingConfig(
            resize_to=resize_to,
            interpolation="bilinear",
            mean=IMAGENET_MEAN,
            std=IMAGENET_STD,
            antialias=True,
            resize_backend="torch",
        )
    else:
        preprocessing = PreprocessingConfig(
            resize_to=resize_to,
            interpolation="bilinear",
            mean=IMAGENET_MEAN,
            std=IMAGENET_STD,
            resize_backend=resize_backend,
        )
    torch.manual_seed(0)
    module = nn.Sequential(
        nn.Conv2d(3, embedding_dim, kernel_size=3, stride=4),
        nn.ReLU(),
        nn.AdaptiveAvgPool2d(1),
        nn.Flatten(),
    )
    spec = EncoderSpec(
        encoder_id=encoder_id,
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
        preprocessing=preprocessing,
    )
    return Encoder(spec, module, resolve_device(device), weights_sha256=weights_sha256)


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

# Phase 17 NLI evaluator (17-16): the pinned mDeBERTa files live in data/models/evaluators and transformers/torch exist
# only in the isolated eval env (experiments/.venv-eval, 17-17), never in the backend venv (D-28).
EVALUATOR_WEIGHTS_DIR = Path(
    os.environ.get("WSI_TEST_EVALUATOR_WEIGHTS_DIR", REPO_ROOT / "data" / "models" / "evaluators")
)


def _eval_runtime_importable() -> bool:
    return importlib.util.find_spec("transformers") is not None and importlib.util.find_spec("torch") is not None


def _nli_files_verify(weights_dir: Path) -> bool:
    from wsi_ai.evaluation.evaluator_specs import get_evaluator_spec
    from wsi_ai.evaluation.evaluator_weights import evaluator_dir, verify_evaluator_dir

    spec = get_evaluator_spec("nli_mdeberta_v3_xnli")
    return verify_evaluator_dir(spec, evaluator_dir(spec, weights_dir)).status == "verified"


def nli_model_available(weights_dir: Path | None = None) -> bool:
    """True only when transformers and torch import AND every pinned mDeBERTa file re-hashes clean.

    The runtime is tested first, so the backend venv (no transformers) never re-hashes the 557 MB weights.
    """
    if not _eval_runtime_importable():
        return False
    return _nli_files_verify(EVALUATOR_WEIGHTS_DIR if weights_dir is None else weights_dir)


requires_nli_model = pytest.mark.skipif(
    not nli_model_available(),
    reason=(
        "mDeBERTa NLI evaluator unavailable: needs transformers and torch (eval env experiments/.venv-eval, built in "
        "17-17) and the verified pinned weights in data/models/evaluators "
        "(python -m wsi_ai.evaluation.evaluator_weights status)"
    ),
)


def _cuda_available() -> bool:
    try:
        import torch

        return torch.cuda.is_available()
    except ImportError:
        return False


requires_cuda = pytest.mark.skipif(not _cuda_available(), reason="CUDA not available")

requires_timm = pytest.mark.skipif(
    importlib.util.find_spec("timm") is None,
    reason="timm not installed (pip install -e '../ai[ml,dev]')",
)


def dual_weights_available() -> bool:
    """Both dual-path encoders installed at REAL_ENCODER_WEIGHTS_DIR (checksum and licence record included)."""
    from wsi_ai.features.encoder_specs import encoder_availability, get_encoder_spec

    return all(
        encoder_availability(get_encoder_spec(encoder_id), REAL_ENCODER_WEIGHTS_DIR)["available"]
        for encoder_id in DUAL_ENCODER_IDS
    )


requires_dual_weights = pytest.mark.skipif(
    not dual_weights_available(),
    reason=(
        "ConvNeXtV2/Swin weights not installed or CC-BY-NC licence not accepted "
        "(python -m wsi_ai.features.weights status ...)"
    ),
)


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


@pytest.fixture
def gpu_lease_free() -> None:
    """Skip a real-CUDA test while a job holds the real GPU lease. Only reads the holder, never acquires."""
    holder = read_holder(REAL_GPU_LOCK_PATH)
    if holder is not None:
        pytest.skip(f"GPU lease held by {holder.holder_kind}:{holder.holder_id}")


@pytest.fixture
def cmu1_manifest():
    """``(slide path, manifest)`` of the real CMU-1 slide with its Phase 2 extraction; skips when absent."""
    slide = REPO_ROOT / "data/raw/CMU-1.svs"
    extraction = REPO_ROOT / "data/processed/slide_f1b85e66658ec8c9/ext_8517d0cebf0b6e74"
    if not slide.is_file() or not extraction.is_dir():
        pytest.skip("CMU-1 slide or its patch manifest is not present")
    return slide, load_patch_manifest(extraction)


# ------------------------------------------------------------ test isolation (D-04)
@pytest.fixture(autouse=True)
def _isolate_wsi_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest) -> None:
    """Keep every test away from the developer's real runtime state.

    No test may touch the real ``data/jobs/gpu.lock*``, ``data/eval_locks/``, split
    files or experiment run directories, and none may reach a running Ollama
    server (port 9 is the closed "discard" port). The same fixture lives in the
    three pytest suites (``src/ai``, ``src/backend``, ``experiments``); later phases
    extend it in place. Phase 7 (07-19) adds ``WSI_PROCESSED_DIR`` and ``WSI_MODELS_DIR``
    so no test reads or writes the real ``data/processed`` caches or the model registry
    (a test run must never become evidence or overwrite a registered model, R-40).
    ``WSI_EXPERIMENTS_RUNS_DIR`` is ``tmp_path`` itself so a relative
    ``output_dir: runs`` inside a test's own tmp tree stays an allowed run dir.
    11-03 adds ``WSI_KNOWLEDGE_DATA_DIR`` and ``WSI_INDEXES_DIR`` (the knowledge
    store and the RAG indexes); ``WSI_KNOWLEDGE_DIR`` stays unset so tests read the
    committed ``knowledge/`` registry, which ``_real_knowledge_state_unchanged``
    guards.
    14-01 (D-17) strips any inherited ``WSI_ALLOW_SYNTHETIC_CORPUS`` except for
    ``ollama``-marked tests, which set it explicitly when they need it.
    """
    monkeypatch.setenv("WSI_OLLAMA_HOST", "http://127.0.0.1:9")
    monkeypatch.setenv("WSI_JOBS_DIR", str(tmp_path / "jobs"))
    monkeypatch.setenv("WSI_EVAL_LOCKS_DIR", str(tmp_path / "eval_locks"))
    monkeypatch.setenv("WSI_SPLITS_DIR", str(tmp_path / "splits"))
    monkeypatch.setenv("WSI_EXPERIMENTS_RUNS_DIR", str(tmp_path))
    monkeypatch.setenv("WSI_KNOWLEDGE_DATA_DIR", str(tmp_path / "knowledge_data"))
    monkeypatch.setenv("WSI_INDEXES_DIR", str(tmp_path / "indexes_rag"))
    monkeypatch.setenv("WSI_PROCESSED_DIR", str(tmp_path / "processed"))
    monkeypatch.setenv("WSI_MODELS_DIR", str(tmp_path / "models"))
    if request.node.get_closest_marker("ollama") is None:
        monkeypatch.delenv("WSI_ALLOW_SYNTHETIC_CORPUS", raising=False)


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


def _assistant_state_snapshot() -> dict[str, tuple[int, int]]:
    """``{repo-relative path: (size, mtime_ns)}`` for the real assistant audit state (R-40)."""
    snapshot: dict[str, tuple[int, int]] = {}
    root = REPO_ROOT / "data" / "assistant"
    if root.is_dir():
        for path in root.rglob("*"):
            # SQLite sidecars of a WAL-mode DB come and go with any read-only open (the 14-01 guard's own, a leaked
            # connection closing late); the owning DB file's size and mtime still show a real write (18-30, as 1ee4d4e)
            if path.name.endswith(_REAL_JOBS_STATE_SQLITE_SIDECARS):
                continue
            if path.is_file() or path.is_symlink():
                stat = path.lstat()
                snapshot[path.relative_to(REPO_ROOT).as_posix()] = (stat.st_size, stat.st_mtime_ns)
    return snapshot


@pytest.fixture(scope="session", autouse=True)
def _real_assistant_state_unchanged():
    """Fail the run if any test changed the real assistant audit DB (R-40, 13-01).

    Phase 13's audit store lives at ``data/assistant/audit.sqlite3``; tests must
    use tmp trees (``WSI_ASSISTANT_DIR``-style isolation), never the real file.
    """
    before = _assistant_state_snapshot()
    yield
    after = _assistant_state_snapshot()
    changed = sorted(k for k in before.keys() | after.keys() if before.get(k) != after.get(k))
    if changed:
        raise AssertionError(f"tests changed the real assistant state: {', '.join(changed)}")


# --------------------------------------------- 14-01 D-17 real-state guard (R-40)
_REAL_JOBS_STATE_EXCLUDED_NAMES = frozenset({"dispatcher.json", "gpu.lock", "gpu.lock.json"})
_REAL_JOBS_STATE_EXCLUDED_DIRS = frozenset({"logs"})
# SQLite sidecars: a read-only open of a WAL-mode DB (this snapshot's own) rewrites -shm,
# so their mtimes are noise; real writes still show in the owning DB's #rows fingerprint.
_REAL_JOBS_STATE_SQLITE_SIDECARS = ("-wal", "-shm", "-journal")


def _assistant_jobs_state_snapshot() -> dict[str, tuple[int, int] | str]:
    """Listing + mtimes plus read-only SQLite fingerprints of data/assistant and data/jobs.

    Keys are repo-relative paths; values are ``(size, mtime_ns)`` or, for
    ``*.sqlite3*`` files, a ``#rows`` fingerprint entry (row count and max
    rowid per table, read through a ``mode=ro`` URI).  Runtime files of a
    concurrently running dev backend are excluded by name.  Missing roots
    snapshot as empty.
    """
    import sqlite3

    snapshot: dict[str, tuple[int, int] | str] = {}
    for rel in ("data/assistant", "data/jobs"):
        base = REPO_ROOT / rel
        if not base.is_dir():
            continue
        for path in sorted(base.rglob("*")):
            if any(part in _REAL_JOBS_STATE_EXCLUDED_DIRS for part in path.relative_to(base).parts):
                continue
            if path.name in _REAL_JOBS_STATE_EXCLUDED_NAMES:
                continue
            if path.name.endswith(_REAL_JOBS_STATE_SQLITE_SIDECARS):
                continue
            if not (path.is_file() or path.is_symlink()):
                continue
            key = path.relative_to(REPO_ROOT).as_posix()
            stat = path.lstat()
            snapshot[key] = (stat.st_size, stat.st_mtime_ns)
            if path.suffixes and path.suffixes[0] == ".sqlite3" and path.is_file():
                try:
                    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
                    try:
                        tables = [
                            row[0]
                            for row in conn.execute(
                                "SELECT name FROM sqlite_master WHERE type='table'"
                            ).fetchall()
                        ]
                        parts = []
                        for table in sorted(tables):
                            count = conn.execute(
                                f'SELECT COUNT(*) FROM "{table}"'  # noqa: S608 - table names come from sqlite_master, never user input
                            ).fetchone()[0]
                            try:
                                maximum = conn.execute(
                                    f'SELECT MAX(rowid) FROM "{table}"'  # noqa: S608 - see above
                                ).fetchone()[0]
                            except Exception:
                                maximum = None
                            parts.append(f"{table}:{count}:{maximum}")
                        snapshot[key + "#rows"] = ";".join(parts)
                    finally:
                        conn.close()
                except Exception as exc:
                    snapshot[key + "#rows"] = f"unreadable:{type(exc).__name__}"
    return snapshot


@pytest.fixture(scope="session", autouse=True)
def _real_assistant_jobs_state_unchanged():
    """Fail the run if any test changed the real data/assistant or data/jobs (R-40, 14-01 D-17)."""
    before = _assistant_jobs_state_snapshot()
    yield
    after = _assistant_jobs_state_snapshot()
    changed = sorted(k for k in before.keys() | after.keys() if before.get(k) != after.get(k))
    if changed:
        raise AssertionError(f"tests changed the real assistant/jobs state: {', '.join(changed)}")
   