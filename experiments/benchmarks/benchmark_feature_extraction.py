"""Measure Phase 3 feature-extraction performance on a real slide + manifest.

Reports (all measured, nothing estimated):
  * patch read throughput (DataLoader only) per worker count
  * read + encode throughput per device / precision / batch size (subset)
  * one full cold extraction (runtime metadata, peak VRAM/RSS, cache size)
  * cache-hit lookup time
  * MIL (ABMIL) forward latency on the resulting bag (random-init model:
    latency only, the output is not a prediction)

Example::

    python experiments/benchmarks/benchmark_feature_extraction.py \\
        --slide data/raw/CMU-1.svs \\
        --manifest data/processed/<slide_id>/<extraction_id> \\
        --weights-dir data/models/encoders \\
        --output perf_results/phase3_feature_extraction.json

The full extraction writes into ``--processed-dir`` (a temporary directory by
default) so benchmarking never touches the application's feature cache.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import sys
import tempfile
import time
from pathlib import Path

import torch
from torch.utils.data import DataLoader
from wsi_ai.features.encoder import EncoderConfig, load_encoder
from wsi_ai.features.encoder_specs import DEFAULT_ENCODER_ID
from wsi_ai.features.extractor import FeatureExtractionConfig, extract_features, software_versions
from wsi_ai.features.patch_dataset import ManifestPatchDataset
from wsi_ai.imaging.patch_manifest import load_patch_manifest
from wsi_ai.models.abmil import ABMIL, ABMILConfig
from wsi_ai.runtime.device import release_cuda_memory, resolve_device, resolve_precision
from wsi_ai.runtime.gpu_lease import GpuBusyError, GpuLeaseConfigError
from wsi_ai.runtime.gpu_session import (
    GPU_BUSY_EXIT_CODE,
    add_gpu_lease_arguments,
    gpu_session,
    validate_lease_mode,
)
from wsi_ai.runtime.paths import gpu_lock_path, repo_root, resolved_paths_summary
from wsi_ai.slide_identity import slide_file_version


def read_throughput(slide, manifest, pre, n, workers, batch_size=32):
    ds = ManifestPatchDataset(slide, manifest, pre, indices=range(min(n, manifest.patch_count)))
    kw = {"batch_size": batch_size, "num_workers": workers, "shuffle": False}
    if workers:
        kw["prefetch_factor"] = 2
    t0 = time.perf_counter()
    count = sum(len(rows) for _, rows in DataLoader(ds, **kw))
    dt = time.perf_counter() - t0
    ds.close()
    return {"num_workers": workers, "patches": count, "seconds": round(dt, 3), "patches_per_second": round(count / dt, 1)}


def encode_throughput(slide, manifest, weights_dir, device, precision, batch_size, workers, n):
    resolved = resolve_device(device)
    encoder = load_encoder(EncoderConfig(DEFAULT_ENCODER_ID, weights_dir), resolved)
    autocast, label = resolve_precision(precision, resolved)
    ds = ManifestPatchDataset(slide, manifest, encoder.preprocessing, indices=range(min(n, manifest.patch_count)))
    kw = {"batch_size": batch_size, "num_workers": workers, "shuffle": False, "pin_memory": resolved.is_cuda}
    if workers:
        kw["prefetch_factor"] = 2
    if resolved.is_cuda:
        torch.cuda.reset_peak_memory_stats()
    # Warm-up batch (cuDNN autotune / lazy init) excluded from timing.
    warm = next(iter(DataLoader(ds, batch_size=batch_size)))[0]
    encoder.encode_batch(warm, autocast)
    if resolved.is_cuda:
        torch.cuda.synchronize()
    t0 = time.perf_counter()
    count = 0
    for images, rows in DataLoader(ds, **kw):
        encoder.encode_batch(images, autocast).cpu()
        count += len(rows)
    if resolved.is_cuda:
        torch.cuda.synchronize()
    dt = time.perf_counter() - t0
    out = {
        "device": resolved.device, "device_name": resolved.name, "precision": label,
        "batch_size": batch_size, "num_workers": workers, "patches": count,
        "seconds": round(dt, 3), "patches_per_second": round(count / dt, 1),
        "peak_gpu_memory_allocated_mb": round(torch.cuda.max_memory_allocated() / 2**20, 1) if resolved.is_cuda else None,
    }
    ds.close()
    del encoder
    release_cuda_memory()
    return out


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--slide", required=True, type=Path)
    ap.add_argument("--manifest", required=True, type=Path, help="Phase 2 extraction directory")
    ap.add_argument("--weights-dir", required=True, type=Path)
    ap.add_argument("--processed-dir", type=Path, default=None)
    ap.add_argument("--subset", type=int, default=768, help="patches per throughput configuration")
    ap.add_argument("--cpu-subset", type=int, default=128)
    ap.add_argument("--output", type=Path,
                    default=repo_root() / "perf_results" / "phase3_feature_extraction.json")
    ap.add_argument("--skip-full", action="store_true", help="skip the full cold extraction")
    ap.add_argument("--device", default="auto",
                    help="device class used for the GPU lease decision only (the benchmark measures "
                         "cuda and cpu configurations itself)")
    add_gpu_lease_arguments(ap, default_min_free_gib=2.0)
    ap.set_defaults(gpu_lease="on")
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        validate_lease_mode(args.gpu_lease, args.device)  # before any CUDA call (R-26)
    except GpuLeaseConfigError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    try:
        with gpu_session(
            device=args.device, mode=args.gpu_lease, holder_kind="cli",
            holder_id=f"benchmark:{os.getpid()}", purpose="benchmark", wait_s=args.lease_wait_s,
            ollama_host=args.ollama_host, min_free_bytes=int(args.min_free_vram_gib * 1024**3),
        ) as session:
            code = _run(args)
    except GpuBusyError as exc:  # never fall back to CPU (D-46, XR-12)
        print(json.dumps({"error": "gpu_busy", "reason": exc.reason, "message": str(exc)}), file=sys.stderr)
        return GPU_BUSY_EXIT_CODE
    print(json.dumps({
        "gpu_session": session.summary(),
        "resolved_paths": resolved_paths_summary(output=args.output, weights_dir=args.weights_dir,
                                                 gpu_lock=gpu_lock_path()),
    }, indent=2))
    return code


def _run(args: argparse.Namespace) -> int:
    manifest = load_patch_manifest(args.manifest)
    from wsi_ai.features.encoder_specs import get_encoder_spec

    pre = get_encoder_spec(DEFAULT_ENCODER_ID).preprocessing
    report: dict = {
        "slide": args.slide.name,
        "slide_id": manifest.slide_id,
        "extraction_id": manifest.extraction_id,
        "patch_count": manifest.patch_count,
        "patch_config": manifest.extraction_config,
        "encoder_id": DEFAULT_ENCODER_ID,
        "host": {"platform": platform.platform(), "cpu_count": __import__("os").cpu_count(),
                 "gpu": torch.cuda.get_device_name(0) if torch.cuda.is_available() else None},
        "software": software_versions(),
        "measured_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }

    print("== patch read throughput")
    report["read_throughput"] = [read_throughput(args.slide, manifest, pre, args.subset, w) for w in (0, 2, 4)]
    for r in report["read_throughput"]:
        print(r)

    print("== read + encode throughput")
    configs = []
    if torch.cuda.is_available():
        configs += [("cuda", "fp16", 32, 2), ("cuda", "fp32", 32, 2), ("cuda", "fp16", 64, 4)]
    configs += [("cpu", "fp32", 16, 4)]
    report["encode_throughput"] = []
    for device, precision, bs, workers in configs:
        n = args.cpu_subset if device == "cpu" else args.subset
        r = encode_throughput(args.slide, manifest, args.weights_dir, device, precision, bs, workers, n)
        print(r)
        report["encode_throughput"].append(r)

    if not args.skip_full:
        print("== full cold extraction (default config)")
        tmp = tempfile.TemporaryDirectory() if args.processed_dir is None else None
        processed = Path(tmp.name) if tmp else args.processed_dir
        cfg = FeatureExtractionConfig()  # application defaults
        encoder = load_encoder(EncoderConfig(DEFAULT_ENCODER_ID, args.weights_dir), resolve_device(cfg.device))
        t0 = time.perf_counter()
        outcome = extract_features(slide_path=args.slide, current_slide_version=slide_file_version(args.slide),
                                   manifest=manifest, encoder=encoder, processed_dir=processed, config=cfg)
        cold = time.perf_counter() - t0
        t0 = time.perf_counter()
        hit = extract_features(slide_path=args.slide, current_slide_version=slide_file_version(args.slide),
                               manifest=manifest, encoder=encoder, processed_dir=processed, config=cfg)
        hit_s = time.perf_counter() - t0
        assert hit.cache_hit
        size = sum(p.stat().st_size for p in outcome.entry.directory.iterdir())
        report["full_extraction"] = {
            "config": cfg.to_dict(),
            "cold_wall_seconds": round(cold, 3),
            "cache_hit_seconds": round(hit_s, 4),
            "cache_size_mb": round(size / 2**20, 2),
            "runtime": outcome.entry.manifest["runtime"],
        }
        print(json.dumps(report["full_extraction"], indent=2))

        emb = outcome.entry.load_embeddings()
        del encoder
        release_cuda_memory()
        lat = {}
        for device in (["cuda"] if torch.cuda.is_available() else []) + ["cpu"]:
            torch.manual_seed(0)
            model = ABMIL(ABMILConfig(in_dim=emb.shape[1], num_classes=2)).to(device).eval()
            x = torch.from_numpy(emb).to(device)
            with torch.inference_mode():
                model(x)  # warm-up
                if device == "cuda":
                    torch.cuda.synchronize()
                t0 = time.perf_counter()
                for _ in range(10):
                    model(x, instance_chunk_size=16384)
                if device == "cuda":
                    torch.cuda.synchronize()
            lat[device] = round((time.perf_counter() - t0) / 10 * 1000, 2)
        report["mil_forward_latency_ms"] = {"bag_size": int(emb.shape[0]), **lat,
                                            "note": "random-init ABMIL; latency only"}
        print(report["mil_forward_latency_ms"])
        if tmp:
            tmp.cleanup()

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2))
    print(f"wrote {args.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
