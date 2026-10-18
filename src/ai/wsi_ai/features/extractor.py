"""Batched, streaming patch feature extraction with persistent caching.

Pipeline for one slide::

    Phase 2 manifest --> ManifestPatchDataset (on-demand read_patch)
                     --> bounded DataLoader (batch_size x prefetch_factor)
                     --> frozen Encoder (inference_mode, optional autocast)
                     --> FeatureCacheWriter (incremental HDF5, atomic publish)

Only ``batch_size x (num_workers x prefetch_factor + 1)`` preprocessed patches
exist in memory at any time; embeddings are copied to CPU and written to disk
batch by batch, so neither patch images nor the slide's embeddings accumulate
in RAM or VRAM.

CUDA out-of-memory policy (``oom_policy``):

* ``split_batch`` (default) — free cached memory, split the failing batch in
  halves and retry, down to ``min_batch_size``. No patch is ever skipped; each
  split is counted in ``runtime.oom_events``. If a batch of ``min_batch_size``
  still fails, extraction stops with ``ExtractionOOMError`` (and the partial
  output is discarded). Retry with a smaller ``batch_size`` or ``device=cpu``.
* ``fail`` — stop at the first OOM with ``ExtractionOOMError``.
"""

from __future__ import annotations

import importlib.metadata
import platform
import time
import uuid
from collections.abc import Callable, Sequence
from contextlib import ExitStack
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import numpy as np
import torch
from torch.utils.data import DataLoader

import wsi_ai
from wsi_ai.features.encoder import (
    Encoder,
    UnsupportedPreprocessingError,
    preprocess_uint8_batch,
)
from wsi_ai.features.feature_store import (
    FeatureCacheEntry,
    FeatureCacheIdentity,
    FeatureCacheWriter,
    find_feature_cache,
)
from wsi_ai.features.patch_dataset import ManifestPatchDataset
from wsi_ai.imaging.patch_manifest import PatchManifest
from wsi_ai.runtime.device import is_cuda_oom, release_cuda_memory, resolve_precision
from wsi_ai.runtime.gpu_lease import DEFAULT_MIN_FREE_BYTES

MULTI_ENCODER_MIN_FREE_BYTES = DEFAULT_MIN_FREE_BYTES
"""Free-VRAM headroom a multi-encoder pass expects (F-01: the single-encoder lease default, 2 GiB).

The headroom itself is checked by ``gpu_session`` before the pass; ``extract_features_multi`` never checks it."""

ProgressCallback = Callable[[str, int, int], None]


class StaleManifestError(RuntimeError):
    """The slide file changed after the patch manifest was created."""


class EmptyManifestError(ValueError):
    """The patch manifest contains no patches."""


class ExtractionOOMError(RuntimeError):
    """CUDA ran out of memory and the OOM policy could not recover."""


@dataclass(frozen=True)
class FeatureExtractionConfig:
    batch_size: int = 32
    num_workers: int = 2
    prefetch_factor: int = 2
    pin_memory: bool | None = None  # None -> True on CUDA
    device: str = "auto"
    precision: str = "auto"
    oom_policy: str = "split_batch"
    min_batch_size: int = 1
    multiprocessing_context: str | None = None

    def __post_init__(self) -> None:
        if self.batch_size < 1 or self.min_batch_size < 1:
            raise ValueError("batch_size and min_batch_size must be >= 1.")
        if self.num_workers < 0 or self.prefetch_factor < 1:
            raise ValueError("num_workers must be >= 0 and prefetch_factor >= 1.")
        if self.oom_policy not in ("split_batch", "fail"):
            raise ValueError("oom_policy must be 'split_batch' or 'fail'.")

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ExtractionOutcome:
    entry: FeatureCacheEntry
    cache_hit: bool


def build_feature_identity(manifest: PatchManifest, encoder: Encoder) -> FeatureCacheIdentity:
    return FeatureCacheIdentity.build(
        manifest,
        encoder_id=encoder.encoder_id,
        encoder_version=encoder.encoder_version,
        encoder_weights_sha256=encoder.weights_sha256,
        preprocessing_fingerprint=encoder.preprocessing.fingerprint(),
    )


def extract_features(
    *,
    slide_path: str | Path,
    current_slide_version: str,
    manifest: PatchManifest,
    encoder: Encoder,
    processed_dir: Path,
    config: FeatureExtractionConfig,
    progress: ProgressCallback | None = None,
    force: bool = False,
) -> ExtractionOutcome:
    """Extract (or reuse) embeddings for every patch in ``manifest``."""
    if current_slide_version != manifest.slide_version:
        raise StaleManifestError(
            f"Slide {manifest.slide_id} changed since patch manifest {manifest.extraction_id} "
            "was created; re-run Phase 2 patch extraction."
        )
    if manifest.patch_count == 0:
        raise EmptyManifestError(f"Patch manifest {manifest.extraction_id} contains no patches.")

    if encoder.preprocessing.resize_backend == "torch":
        # D-25: torch-backend encoders have one extraction implementation, the multi-encoder path.
        return extract_features_multi(
            slide_path=slide_path,
            current_slide_version=current_slide_version,
            manifest=manifest,
            encoders=[encoder],
            processed_dir=processed_dir,
            config=config,
            progress=progress,
            force=force,
        )[0]

    identity = build_feature_identity(manifest, encoder)
    if not force:
        hit = find_feature_cache(
            processed_dir, identity,
            expected_patch_count=manifest.patch_count, expected_dim=encoder.embedding_dim,
        )
        if hit is not None:
            if progress:
                progress("cache_hit", manifest.patch_count, manifest.patch_count)
            return ExtractionOutcome(entry=hit, cache_hit=True)

    autocast_dtype, precision_label = resolve_precision(config.precision, encoder.resolved_device)
    use_cuda = encoder.resolved_device.is_cuda
    pin_memory = use_cuda if config.pin_memory is None else config.pin_memory

    dataset = ManifestPatchDataset(slide_path, manifest, encoder.preprocessing)
    loader_kwargs: dict[str, Any] = {
        "batch_size": config.batch_size,
        "shuffle": False,
        "num_workers": config.num_workers,
        "pin_memory": pin_memory,
        "drop_last": False,
    }
    if config.num_workers > 0:
        loader_kwargs["prefetch_factor"] = config.prefetch_factor
        loader_kwargs["persistent_workers"] = False
        if config.multiprocessing_context:
            loader_kwargs["multiprocessing_context"] = config.multiprocessing_context
    loader = DataLoader(dataset, **loader_kwargs)

    stats = {"oom_events": 0, "smallest_batch_used": config.batch_size}
    total = manifest.patch_count
    done = 0
    if use_cuda:
        torch.cuda.reset_peak_memory_stats(encoder.device)
    started = time.perf_counter()
    read_wait = 0.0
    encode_time = 0.0

    encoder_metadata = encoder.identity() | {
        "display_name": encoder.spec.display_name,
        "architecture": encoder.spec.architecture,
        "license": encoder.spec.license,
        "source": encoder.spec.source,
    }
    try:
        with FeatureCacheWriter(
            processed_dir, identity, manifest, encoder.embedding_dim, encoder_metadata
        ) as writer:
            if progress:
                progress("feature_extraction", 0, total)
            t_wait = time.perf_counter()
            for images, rows in loader:
                read_wait += time.perf_counter() - t_wait
                t_enc = time.perf_counter()
                emb = _encode_resilient(encoder, images, autocast_dtype, config, stats)
                emb_np = emb.cpu().numpy()
                encode_time += time.perf_counter() - t_enc
                writer.write_batch(rows.numpy(), emb_np)
                done += int(rows.shape[0])
                del images, emb, emb_np
                if progress:
                    progress("feature_extraction", done, total)
                t_wait = time.perf_counter()

            elapsed = time.perf_counter() - started
            runtime = {
                "device": encoder.resolved_device.to_dict(),
                "precision": precision_label,
                "batch_size": config.batch_size,
                "num_workers": config.num_workers,
                "prefetch_factor": config.prefetch_factor if config.num_workers > 0 else None,
                "pin_memory": pin_memory,
                "oom_policy": config.oom_policy,
                "oom_events": stats["oom_events"],
                "smallest_batch_used": stats["smallest_batch_used"],
                "patch_count": done,
                "runtime_seconds": round(elapsed, 3),
                "patches_per_second": round(done / elapsed, 2) if elapsed > 0 else None,
                "main_process_wait_for_data_seconds": round(read_wait, 3),
                "encode_seconds": round(encode_time, 3),
                "peak_gpu_memory_allocated_bytes": (
                    int(torch.cuda.max_memory_allocated(encoder.device)) if use_cuda else None
                ),
                "process_peak_rss_bytes": _peak_rss_bytes(),
                "software": software_versions(),
            }
            entry = writer.commit(runtime)
    finally:
        del loader
        dataset.close()
        if use_cuda:
            release_cuda_memory()
    return ExtractionOutcome(entry=entry, cache_hit=False)


def effective_precision(encoder: Encoder, config: FeatureExtractionConfig) -> str:
    """Precision string handed to ``resolve_precision`` for one encoder of a multi-encoder pass (D-18).

    ``spec.auto_precision`` applies only when the config says ``auto``, the device is CUDA and the spec sets
    one; every other case keeps ``config.precision``.
    """
    if config.precision == "auto" and encoder.resolved_device.is_cuda and encoder.spec.auto_precision:
        return encoder.spec.auto_precision
    return config.precision


def extract_features_multi(
    *,
    slide_path: str | Path,
    current_slide_version: str,
    manifest: PatchManifest,
    encoders: Sequence[Encoder],
    processed_dir: Path,
    config: FeatureExtractionConfig,
    progress: ProgressCallback | None = None,
    force: bool = False,
) -> list[ExtractionOutcome]:
    """Read every patch once and publish one feature cache per missing encoder (D-20..D-25).

    One raw uint8 ``DataLoader`` feeds every encoder: each batch is copied to the device once, preprocessed
    once per distinct preprocessing fingerprint, then encoded by each encoder with its own precision and its
    own OOM split. All caches are finalized before any is published, and any failure before the first publish
    aborts every writer, so a read, encode or finalize error publishes nothing. The publishes themselves are
    successive renames, not one atomic step: an error or crash between two of them can leave a subset of the
    caches, each individually valid and reused (cache hit) on the rerun. Outcomes are returned in ``encoders`` order.
    """
    encoders = list(encoders)
    if not encoders:
        raise ValueError("extract_features_multi needs at least one encoder.")
    ids = [enc.encoder_id for enc in encoders]
    if len(set(ids)) != len(ids):
        raise ValueError(f"Duplicate encoder ids in one multi-encoder pass: {sorted(ids)}")
    if current_slide_version != manifest.slide_version:
        raise StaleManifestError(
            f"Slide {manifest.slide_id} changed since patch manifest {manifest.extraction_id} "
            "was created; re-run Phase 2 patch extraction."
        )
    if manifest.patch_count == 0:
        raise EmptyManifestError(f"Patch manifest {manifest.extraction_id} contains no patches.")
    devices = {enc.resolved_device.device for enc in encoders}
    if len(devices) != 1:
        raise ValueError(f"All encoders of one pass must share a device, got {sorted(devices)}.")
    for enc in encoders:
        prep = enc.preprocessing
        if prep.resize_to is not None and prep.resize_backend != "torch":
            raise UnsupportedPreprocessingError(
                f"Encoder '{enc.encoder_id}' resizes with resize_backend={prep.resize_backend!r}; "
                "the multi-encoder path only supports resize_backend='torch' (or no resize)."
            )

    identities = [build_feature_identity(manifest, enc) for enc in encoders]
    outcomes: list[ExtractionOutcome | None] = [None] * len(encoders)
    missing: list[int] = []
    for i, (enc, identity) in enumerate(zip(encoders, identities, strict=True)):
        hit = None
        if not force:
            hit = find_feature_cache(
                processed_dir, identity,
                expected_patch_count=manifest.patch_count, expected_dim=enc.embedding_dim,
            )
        if hit is not None:
            outcomes[i] = ExtractionOutcome(entry=hit, cache_hit=True)
        else:
            missing.append(i)
    if not missing:
        if progress:
            progress("cache_hit", manifest.patch_count, manifest.patch_count)
        return [o for o in outcomes if o is not None]

    resolved_device = encoders[0].resolved_device
    device = encoders[0].device
    use_cuda = resolved_device.is_cuda
    pin_memory = use_cuda if config.pin_memory is None else config.pin_memory

    precisions = {
        i: resolve_precision(effective_precision(encoders[i], config), encoders[i].resolved_device)
        for i in missing
    }
    stats = {i: {"oom_events": 0, "smallest_batch_used": config.batch_size} for i in missing}
    encode_time = {i: 0.0 for i in missing}
    groups: dict[str, list[int]] = {}
    for i in missing:
        groups.setdefault(encoders[i].preprocessing.fingerprint(), []).append(i)

    metadata = {
        i: encoders[i].identity()
        | {
            "display_name": encoders[i].spec.display_name,
            "architecture": encoders[i].spec.architecture,
            "license": encoders[i].spec.license,
            "source": encoders[i].spec.source,
            "library": encoders[i].spec.library,
            "library_model_name": encoders[i].spec.library_model_name,
            "weights_revision": encoders[i].spec.weights_revision,
            "license_id": encoders[i].spec.license_id,
            "pooling": encoders[i].spec.pooling,
        }
        for i in missing
    }

    dataset = ManifestPatchDataset(slide_path, manifest, raw=True)
    loader_kwargs: dict[str, Any] = {
        "batch_size": config.batch_size,
        "shuffle": False,
        "num_workers": config.num_workers,
        "pin_memory": pin_memory,
        "drop_last": False,
    }
    if config.num_workers > 0:
        loader_kwargs["prefetch_factor"] = config.prefetch_factor
        loader_kwargs["persistent_workers"] = False
        if config.multiprocessing_context:
            loader_kwargs["multiprocessing_context"] = config.multiprocessing_context
    loader = DataLoader(dataset, **loader_kwargs)

    total = manifest.patch_count
    done = 0
    read_wait = 0.0
    preprocess_time = 0.0
    try:
        with ExitStack() as stack:
            writers = {
                i: stack.enter_context(
                    FeatureCacheWriter(
                        processed_dir, identities[i], manifest, encoders[i].embedding_dim, metadata[i]
                    )
                )
                for i in missing
            }
            if use_cuda:
                torch.cuda.reset_peak_memory_stats(device)
            started = time.perf_counter()
            if progress:
                progress("feature_extraction", 0, total)
            t_wait = time.perf_counter()
            for raw, rows in loader:
                read_wait += time.perf_counter() - t_wait
                rows_np = rows.numpy()
                on_device = raw.to(device, non_blocking=pin_memory)
                for group in groups.values():
                    t_prep = time.perf_counter()
                    try:
                        x = preprocess_uint8_batch(on_device, encoders[group[0]].preprocessing)
                        if use_cuda:
                            torch.cuda.synchronize(device)
                    except Exception as exc:
                        if not is_cuda_oom(exc):
                            raise
                        release_cuda_memory()
                        raise ExtractionOOMError(
                            f"CUDA out of memory preprocessing a batch of {int(raw.shape[0])} patches "
                            f"(batch_size={config.batch_size}, device={resolved_device.device}). "
                            "Retry with a smaller batch_size or device=cpu."
                        ) from exc
                    preprocess_time += time.perf_counter() - t_prep
                    for i in group:
                        t_enc = time.perf_counter()
                        emb = _encode_resilient(
                            encoders[i], x, precisions[i][0], config, stats[i]
                        )
                        emb_np = emb.cpu().numpy()
                        encode_time[i] += time.perf_counter() - t_enc
                        writers[i].write_batch(rows_np, emb_np)
                        del emb, emb_np
                    del x
                done += int(rows.shape[0])
                del raw, on_device
                if progress:
                    progress("feature_extraction", done, total)
                t_wait = time.perf_counter()

            elapsed = time.perf_counter() - started
            pass_info = {
                "pass_id": uuid.uuid4().hex[:16],
                "written_encoder_ids": [ids[i] for i in missing],
                "cache_hit_encoder_ids": [ids[i] for i, o in enumerate(outcomes) if o is not None],
                "shared_read": True,
                "rows_loaded": done,
                "preprocess_seconds": round(preprocess_time, 3),
            }
            peak_gpu = int(torch.cuda.max_memory_allocated(device)) if use_cuda else None
            software = software_versions()
            peak_rss = _peak_rss_bytes()
            for i in missing:
                writers[i].finalize(
                    {
                        "device": encoders[i].resolved_device.to_dict(),
                        "precision": precisions[i][1],
                        "batch_size": config.batch_size,
                        "num_workers": config.num_workers,
                        "prefetch_factor": config.prefetch_factor if config.num_workers > 0 else None,
                        "pin_memory": pin_memory,
                        "oom_policy": config.oom_policy,
                        "oom_events": stats[i]["oom_events"],
                        "smallest_batch_used": stats[i]["smallest_batch_used"],
                        "patch_count": done,
                        "runtime_seconds": round(elapsed, 3),
                        "patches_per_second": round(done / elapsed, 2) if elapsed > 0 else None,
                        "main_process_wait_for_data_seconds": round(read_wait, 3),
                        "encode_seconds": round(encode_time[i], 3),
                        "peak_gpu_memory_allocated_bytes": peak_gpu,
                        "process_peak_rss_bytes": peak_rss,
                        "software": software,
                        "multi_encoder_pass": pass_info,
                    }
                )
            for i in missing:
                outcomes[i] = ExtractionOutcome(entry=writers[i].publish(), cache_hit=False)
    finally:
        del loader
        dataset.close()
        if use_cuda:
            release_cuda_memory()
    return [o for o in outcomes if o is not None]


def _encode_resilient(
    encoder: Encoder,
    batch: torch.Tensor,
    autocast_dtype,
    config: FeatureExtractionConfig,
    stats: dict[str, int],
) -> torch.Tensor:
    try:
        return encoder.encode_batch(batch, autocast_dtype)
    except Exception as exc:  # noqa: BLE001 - re-raised unless it is a CUDA OOM
        if not is_cuda_oom(exc):
            raise
        release_cuda_memory()
        size = int(batch.shape[0])
        if config.oom_policy == "fail" or size <= config.min_batch_size:
            raise ExtractionOOMError(
                f"CUDA out of memory encoding a batch of {size} patches "
                f"(batch_size={config.batch_size}, precision={config.precision}, "
                f"device={encoder.resolved_device.device}). Retry with a smaller "
                "batch_size, precision=fp16, or device=cpu."
            ) from exc
        stats["oom_events"] += 1
        half = size // 2
        stats["smallest_batch_used"] = min(stats["smallest_batch_used"], half)
        first = _encode_resilient(encoder, batch[:half], autocast_dtype, config, stats).cpu()
        second = _encode_resilient(encoder, batch[half:], autocast_dtype, config, stats).cpu()
        return torch.cat([first, second], dim=0)


def _distribution_version(name: str) -> str | None:
    """Installed version via package metadata (no import of the package itself)."""
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return None


def software_versions() -> dict[str, str | None]:
    import torchvision

    try:
        import openslide

        openslide_version = getattr(openslide, "__version__", None)
        library_version = getattr(openslide, "__library_version__", None)
    except Exception:  # pragma: no cover
        openslide_version = library_version = None
    return {
        "python": platform.python_version(),
        "torch": torch.__version__,
        "torchvision": torchvision.__version__,
        "timm": _distribution_version("timm"),
        "safetensors": _distribution_version("safetensors"),
        "cuda_runtime": torch.version.cuda,
        "numpy": np.__version__,
        "openslide_python": openslide_version,
        "openslide_library": library_version,
        "wsi_ai": wsi_ai.__version__,
    }


def _peak_rss_bytes() -> int | None:
    try:
        import resource  # POSIX only

        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    except Exception:  # pragma: no cover
        return None
    # Linux reports KiB, macOS reports bytes.
    return int(peak if platform.system() == "Darwin" else peak * 1024)
