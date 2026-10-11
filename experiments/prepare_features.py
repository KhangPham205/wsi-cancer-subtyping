"""Batch-prepare Phase 2 patch manifests and Phase 3 feature caches for a labeled dataset.

For every slide in the validated dataset manifest:

 1. resolve ``data_dir / slide_ref`` and verify its registry ``slide_id``;
 2. Phase 2 (shared ``wsi_ai.imaging`` code): tissue mask on a bounded
    thumbnail -> deterministic tissue-filtered patch grid -> persisted
    manifest (reused if an identical one already exists);
 3. Phase 3: stream patches through the frozen encoder into the persistent
    feature cache (a compatible existing cache is reused, never recomputed).

The encoder is loaded once. Slides that fail (unreadable file, missing MPP for
``--target-mpp``, no tissue patches) are reported and never silently replaced.

Example::

    python experiments/prepare_features.py --task-config experiments/configs/my_task.yaml \\
        --data-dir data/raw --processed-dir data/processed \\
        --weights-dir data/models/encoders --target-mpp 0.5 --output-size 256
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path, PurePosixPath

from wsi_ai.features.encoder import EncoderConfig, load_encoder
from wsi_ai.features.encoder_specs import DEFAULT_ENCODER_ID
from wsi_ai.features.extractor import FeatureExtractionConfig, extract_features
from wsi_ai.imaging.patch_extraction import (
    ExtractionResolutionMode,
    PatchExtractionConfig,
    resolve_level0_footprint,
)
from wsi_ai.imaging.patch_manifest import (
    PatchManifestError,
    compute_extraction_id,
    load_patch_manifest,
    write_patch_manifest,
)
from wsi_ai.imaging.patch_sampling import PatchGridConfig, generate_patch_grid
from wsi_ai.imaging.tissue_detection import (
    TissueDetectionConfig,
    compute_mask_id,
    detect_tissue,
    read_thumbnail,
)
from wsi_ai.runtime.device import resolve_device
from wsi_ai.runtime.gpu_lease import GpuBusyError, GpuLeaseConfigError
from wsi_ai.runtime.gpu_session import (
    GPU_BUSY_EXIT_CODE,
    add_gpu_lease_arguments,
    gpu_session,
    validate_lease_mode,
)
from wsi_ai.runtime.paths import gpu_lock_path, resolved_paths_summary
from wsi_ai.slide_identity import compute_slide_id, slide_file_version
from wsi_ai.tasks.labels import load_labeled_dataset
from wsi_ai.tasks.task_config import load_task_config


def prepare_manifest(slide_path: Path, slide_id: str, processed_dir: Path, patch_cfg: PatchExtractionConfig,
                     tissue_cfg: TissueDetectionConfig):
    """Create (or reuse) the Phase 2 manifest for one slide."""
    import openslide

    version = slide_file_version(slide_path)
    osr = openslide.OpenSlide(str(slide_path))
    try:
        width, height = osr.dimensions
        downsamples = [float(d) for d in osr.level_downsamples]
        mpp_x = _float(osr.properties.get(openslide.PROPERTY_NAME_MPP_X))
        mpp_y = _float(osr.properties.get(openslide.PROPERTY_NAME_MPP_Y))
        thumb = read_thumbnail(osr, tissue_cfg.thumbnail_max_dimension)
    finally:
        osr.close()
    mask = detect_tissue(thumb, width, height, tissue_cfg)
    mask_id = compute_mask_id(slide_id, version, tissue_cfg.cache_key())
    # Same geometry resolution as the backend: the ID gains the tolerance only
    # when it changed the footprint, so both paths name the same extraction (D-13).
    resolution = resolve_level0_footprint(patch_cfg, mpp_x, mpp_y, downsamples)
    extraction_id = compute_extraction_id(
        slide_id, patch_cfg, None, mask_id,
        mpp_tolerance_applied=resolution.mpp_tolerance_applied,
    )
    out_dir = processed_dir / slide_id / extraction_id
    try:
        existing = load_patch_manifest(out_dir)
        if existing.slide_version == version:
            return existing, True
    except PatchManifestError:
        pass
    grid = generate_patch_grid(PatchGridConfig(extraction=patch_cfg), width, height, downsamples,
                               slide_mpp_x=mpp_x, slide_mpp_y=mpp_y, tissue_mask=mask)
    write_patch_manifest(out_dir, slide_id=slide_id, slide_version=version, slide_width=width,
                         slide_height=height, extraction_id=extraction_id, tissue_mask_id=mask_id,
                         config=patch_cfg, result=grid)
    return load_patch_manifest(out_dir), False


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--task-config", required=True, type=Path)
    ap.add_argument("--data-dir", required=True, type=Path)
    ap.add_argument("--processed-dir", required=True, type=Path)
    ap.add_argument("--weights-dir", required=True, type=Path)
    ap.add_argument("--encoder-id", default=DEFAULT_ENCODER_ID)
    res = ap.add_mutually_exclusive_group(required=True)
    res.add_argument("--target-mpp", type=float, help="physical patch resolution (requires slide MPP)")
    res.add_argument("--native-level", type=int, help="native pyramid level (no MPP required)")
    ap.add_argument("--output-size", type=int, default=256)
    ap.add_argument("--min-tissue-fraction", type=float, default=0.1)
    ap.add_argument("--max-patches", type=int, default=100_000)
    ap.add_argument("--device", default="auto")
    ap.add_argument("--precision", default="auto")
    ap.add_argument("--batch-size", type=int, default=32)
    ap.add_argument("--num-workers", type=int, default=2)
    ap.add_argument("--report", type=Path, default=None, help="write a JSON summary here")
    add_gpu_lease_arguments(ap, default_min_free_gib=2.0)
    args = ap.parse_args(argv)
    try:
        validate_lease_mode(args.gpu_lease, args.device)  # before any CUDA call (R-26)
    except GpuLeaseConfigError as exc:
        print(str(exc), file=sys.stderr)
        return 2

    task = load_task_config(args.task_config)
    if task.dataset_manifest is None:
        raise SystemExit("The task config must set dataset_manifest.")
    dataset = load_labeled_dataset(task.dataset_manifest, task, data_dir=args.data_dir, require_files=True)

    if args.target_mpp is not None:
        patch_cfg = PatchExtractionConfig(
            output_width=args.output_size, output_height=args.output_size,
            resolution_mode=ExtractionResolutionMode.TARGET_MPP, target_mpp_x=args.target_mpp,
            target_mpp_y=args.target_mpp, min_tissue_fraction=args.min_tissue_fraction,
            max_patch_count=args.max_patches,
        )
    else:
        patch_cfg = PatchExtractionConfig(
            output_width=args.output_size, output_height=args.output_size,
            resolution_mode=ExtractionResolutionMode.NATIVE_LEVEL, native_level=args.native_level,
            min_tissue_fraction=args.min_tissue_fraction, max_patch_count=args.max_patches,
        )
    tissue_cfg = TissueDetectionConfig()
    extract_cfg = FeatureExtractionConfig(batch_size=args.batch_size, num_workers=args.num_workers,
                                          device=args.device, precision=args.precision)
    try:
        with gpu_session(
            device=args.device, mode=args.gpu_lease, holder_kind="cli",
            holder_id=f"prepare_features:{os.getpid()}", purpose="batch_features",
            wait_s=args.lease_wait_s, ollama_host=args.ollama_host,
            min_free_bytes=int(args.min_free_vram_gib * 1024**3),
        ) as session:
            device = resolve_device(args.device)
            if device.fallback_reason:
                print(f"NOTE: device=auto fell back to CPU ({device.fallback_reason}); extraction will be slow.")
            encoder = load_encoder(EncoderConfig(args.encoder_id, args.weights_dir), device)

            rows = []
            started = time.perf_counter()
            for i, sample in enumerate(dataset.samples, start=1):
                slide_path = args.data_dir / sample.slide_ref
                row = {"slide_id": sample.slide_id, "slide_ref": sample.slide_ref}
                try:
                    if compute_slide_id(PurePosixPath(sample.slide_ref)) != sample.slide_id:
                        raise ValueError("slide_id does not match slide_ref")
                    manifest, reused_manifest = prepare_manifest(slide_path, sample.slide_id, args.processed_dir,
                                                                 patch_cfg, tissue_cfg)
                    if manifest.patch_count == 0:
                        raise ValueError("no patches passed the tissue filter")
                    outcome = extract_features(slide_path=slide_path, current_slide_version=slide_file_version(slide_path),
                                               manifest=manifest, encoder=encoder, processed_dir=args.processed_dir,
                                               config=extract_cfg)
                    row |= {"status": "ok", "extraction_id": manifest.extraction_id, "manifest_reused": reused_manifest,
                            "patch_count": manifest.patch_count, "feature_id": outcome.entry.feature_id,
                            "feature_cache_hit": outcome.cache_hit}
                except Exception as exc:  # report per slide, continue with the rest
                    row |= {"status": "failed", "error": f"{type(exc).__name__}: {exc}"}
                rows.append(row)
                print(f"[{i}/{len(dataset.samples)}] {sample.slide_ref}: {row['status']}"
                      + (f" ({row.get('patch_count')} patches, {row.get('feature_id')})" if row["status"] == "ok" else f" - {row['error']}"))
                if session.lease is not None:
                    session.lease.update_holder(progress={"done": i, "total": len(dataset.samples)})

    except GpuBusyError as exc:  # never fall back to CPU (D-46, XR-12)
        print(json.dumps({"error": "gpu_busy", "reason": exc.reason, "message": str(exc)}), file=sys.stderr)
        return GPU_BUSY_EXIT_CODE

    summary = {
        "task_id": task.task_id,
        "dataset_sha256": dataset.sha256,
        "encoder_id": args.encoder_id,
        "patch_config": {k: getattr(patch_cfg, k) if not hasattr(getattr(patch_cfg, k), "value") else getattr(patch_cfg, k).value
                         for k in ("output_width", "output_height", "resolution_mode", "target_mpp_x", "target_mpp_y",
                                   "native_level", "min_tissue_fraction")},
        "device": device.to_dict(),
        "gpu_session": session.summary(),
        "resolved_paths": resolved_paths_summary(processed_dir=args.processed_dir, weights_dir=args.weights_dir,
                                                 gpu_lock=gpu_lock_path()),
        "seconds": round(time.perf_counter() - started, 1),
        "ok": sum(r["status"] == "ok" for r in rows),
        "failed": sum(r["status"] == "failed" for r in rows),
        "slides": rows,
    }
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(summary, indent=2))
    print(f"Done: {summary['ok']} ok, {summary['failed']} failed in {summary['seconds']} s.")
    return 0 if summary["failed"] == 0 else 1


def _float(v):
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None


if __name__ == "__main__":
    sys.exit(main())
