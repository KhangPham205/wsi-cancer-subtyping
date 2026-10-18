"""AI worker process: runs one feature-extraction or inference job.

Launched by the backend dispatcher as a separate OS process::

    python -m wsi_ai.workers.analysis_worker --db <jobs.sqlite3> --job-id <job_id>

The worker owns every heavy resource it uses — its OpenSlide handles, the
encoder and MIL model, CUDA context, and open files — and releases them when
it exits. Nothing live is shared with the FastAPI process; the two only
communicate through the job store. Progress is reported from the actual stage
and patch counts (throttled), never estimated.
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
import time
import traceback
from pathlib import Path
from typing import Any

from wsi_ai.workers.job_store import STATUS_RUNNING, JobRecord, JobStore

logger = logging.getLogger("wsi_ai.worker")

JOB_FEATURE_EXTRACTION = "feature_extraction"
JOB_INFERENCE = "inference"
JOB_TYPES = (JOB_FEATURE_EXTRACTION, JOB_INFERENCE)


class ThrottledProgress:
    """Write progress to the job store at most every ``interval`` seconds."""

    def __init__(self, store: JobStore, job_id: str, interval: float = 0.5) -> None:
        self.store = store
        self.job_id = job_id
        self.interval = interval
        self._last = 0.0
        self._last_stage: str | None = None

    def __call__(self, stage: str, done: int, total: int) -> None:
        now = time.monotonic()
        if stage != self._last_stage or done >= total or now - self._last >= self.interval:
            self.store.update_progress(self.job_id, stage, done, total)
            self._last = now
            self._last_stage = stage


def run_job(job: JobRecord, progress) -> dict[str, Any]:
    if job.job_type == JOB_FEATURE_EXTRACTION:
        return run_feature_extraction_job(job.spec, progress)
    if job.job_type == JOB_INFERENCE:
        return run_inference_job(job.spec, progress)
    raise ValueError(f"Unknown job type '{job.job_type}'.")


def run_feature_extraction_job(spec: dict[str, Any], progress) -> dict[str, Any]:
    """Extract every encoder of one extraction in a single pass (D-26, D-27).

    Order: slide/manifest checks, then specs, availability, torch-free identities and cache hits for *all*
    encoder ids, then (only when something is missing) the device, the missing encoders and one
    ``extract_features_multi`` call. The GPU order (lease, Ollama unload, headroom) is the single
    ``gpu_session`` in ``main()``; this function never arbitrates the GPU itself (F-01).
    """
    from wsi_ai.features.encoder import (
        EncoderConfig,
        EncoderUnavailableError,
        load_encoder,
    )
    from wsi_ai.features.encoder_specs import encoder_availability, get_encoder_spec
    from wsi_ai.features.extractor import (
        EmptyManifestError,
        FeatureExtractionConfig,
        StaleManifestError,
        extract_features_multi,
    )
    from wsi_ai.features.feature_store import FeatureCacheIdentity, find_feature_cache
    from wsi_ai.imaging.patch_manifest import load_patch_manifest
    from wsi_ai.runtime.device import (
        DeviceUnavailableError,
        release_cuda_memory,
        resolve_device,
    )
    from wsi_ai.slide_identity import slide_file_version

    slide_path = Path(spec["slide_path"])
    current = slide_file_version(slide_path)
    if current != spec["expected_slide_version"]:
        raise StaleManifestError("The slide file changed after the job was submitted.")
    manifest = load_patch_manifest(Path(spec["extraction_dir"]))
    if manifest.slide_id != spec["slide_id"]:
        raise ValueError("Patch manifest belongs to a different slide.")
    if manifest.patch_count == 0:
        raise EmptyManifestError(f"Patch manifest {manifest.extraction_id} contains no patches.")

    config = FeatureExtractionConfig(**spec["extraction"])
    weights_dir = Path(spec["encoder_weights_dir"])
    processed_dir = Path(spec["processed_dir"])

    # Torch-free resolution of every part before anything is loaded: (encoder spec, feature_id, cache hit or None).
    ids = list(spec.get("encoder_ids") or [spec["encoder_id"]])
    parts = []
    for encoder_id in ids:
        encoder_spec = get_encoder_spec(encoder_id)
        availability = encoder_availability(encoder_spec, weights_dir)
        if not availability["available"]:
            reason = availability["reason"] or "Encoder weights are not available."
            if encoder_spec.encoder_id not in reason:
                reason = f"Encoder '{encoder_spec.encoder_id}': {reason}"
            raise EncoderUnavailableError(reason)
        identity = FeatureCacheIdentity.build(
            manifest,
            encoder_id=encoder_spec.encoder_id,
            encoder_version=encoder_spec.encoder_version,
            encoder_weights_sha256=availability["weights_sha256"],
            preprocessing_fingerprint=encoder_spec.preprocessing.fingerprint(),
        )
        entry = find_feature_cache(
            processed_dir, identity,
            expected_patch_count=manifest.patch_count, expected_dim=encoder_spec.embedding_dim,
        )
        parts.append((encoder_spec, identity.feature_id(), entry))

    if "feature_ids" in spec and list(spec["feature_ids"]) != [feature_id for _, feature_id, _ in parts]:
        raise EncoderUnavailableError("Installed encoder weights changed after the job was submitted.")  # D-27

    entries = [entry for _, _, entry in parts]
    cache_hits = [entry is not None for entry in entries]
    missing = [i for i, hit in enumerate(cache_hits) if not hit]
    if not missing:
        progress("cache_hit", manifest.patch_count, manifest.patch_count)
    else:
        if (config.device or "auto").lower() == "auto" and any(parts[i][0].library == "timm" for i in missing):
            import torch

            if not torch.cuda.is_available():  # never a silent CPU fallback for the timm encoders (R-26)
                raise DeviceUnavailableError(
                    "CUDA is not available; set device=cpu explicitly to run the timm encoders on the CPU."
                )
        device = resolve_device(config.device)
        progress("loading_encoder", 0, manifest.patch_count)
        encoders: list = []
        try:
            for i in missing:
                encoders.append(load_encoder(EncoderConfig(parts[i][0].encoder_id, weights_dir), device))
            outcomes = extract_features_multi(
                slide_path=slide_path,
                current_slide_version=current,
                manifest=manifest,
                encoders=encoders,
                processed_dir=processed_dir,
                config=config,
                progress=progress,
            )
        finally:
            del encoders
            release_cuda_memory()
        for i, outcome in zip(missing, outcomes, strict=True):
            entries[i] = outcome.entry
            cache_hits[i] = outcome.cache_hit

    first = entries[0]
    return {
        "feature_id": first.feature_id,
        "cache_hit": cache_hits[0],
        "patch_count": first.patch_count,
        "embedding_dim": first.embedding_dim,
        "encoder_id": first.identity["encoder_id"],
        "extraction_id": first.identity["extraction_id"],
        "runtime": first.manifest.get("runtime"),
        "feature_ids": [entry.feature_id for entry in entries],
        "encoder_ids": [entry.identity["encoder_id"] for entry in entries],
        "cache_hits": cache_hits,
        "embedding_dims": [entry.embedding_dim for entry in entries],
    }


def run_inference_job(spec: dict[str, Any], progress) -> dict[str, Any]:
    from wsi_ai.features.extractor import FeatureExtractionConfig, StaleManifestError
    from wsi_ai.inference.pipeline import SlideInferenceRequest, run_slide_inference
    from wsi_ai.slide_identity import slide_file_version

    slide_path = Path(spec["slide_path"])
    if slide_file_version(slide_path) != spec["expected_slide_version"]:
        raise StaleManifestError("The slide file changed after the job was submitted.")
    request = SlideInferenceRequest(
        slide_id=spec["slide_id"],
        slide_path=slide_path,
        extraction_dir=Path(spec["extraction_dir"]),
        model_id=spec["model_id"],
        processed_dir=Path(spec["processed_dir"]),
        models_dir=Path(spec["models_dir"]),
        encoder_weights_dir=Path(spec["encoder_weights_dir"]),
        extraction=FeatureExtractionConfig(**spec["extraction"]),
        allow_synthetic_models=bool(spec.get("allow_synthetic_models", False)),
    )
    result = run_slide_inference(request, progress)
    # The job spec's ``feature_ids`` is informational: the pipeline recomputes every part itself (D-22). The
    # dedup key stays the inference id; a stored 1.0 result has no list keys, so they fall back to part 0.
    return {
        "inference_id": result["inference_id"],
        "feature_cache_id": result["feature_cache_id"],
        "feature_cache_ids": list(result.get("feature_cache_ids") or [result["feature_cache_id"]]),
        "encoder_ids": list(result.get("encoder_ids") or [result["encoder_id"]]),
        "has_class_contribution": bool(result.get("has_class_contribution", False)),
        "predicted_class": result["predicted_class"],
        "model_id": result["model_id"],
        "reused_existing_result": bool(result.get("reused_existing_result", False)),
    }


def classify_error(exc: BaseException) -> tuple[str, str]:
    """Map an exception to a stable error code and a user-safe message."""
    from wsi_ai.features.encoder import EncoderUnavailableError
    from wsi_ai.features.encoder_specs import UnknownEncoderError
    from wsi_ai.features.extractor import EmptyManifestError, ExtractionOOMError, StaleManifestError
    from wsi_ai.features.feature_store import FeatureCacheBusyError, FeatureCacheError
    from wsi_ai.imaging.patch_manifest import PatchManifestError
    from wsi_ai.models.abmil import EmptyBagError
    from wsi_ai.models.checkpoint import CheckpointError, IncompatibleCheckpointError
    from wsi_ai.models.model_registry import ModelNotFoundError
    from wsi_ai.runtime.device import DeviceUnavailableError, PrecisionError
    from wsi_ai.runtime.gpu_lease import GpuBusyError
    from wsi_ai.runtime.paths import PathConfigError

    if isinstance(exc, GpuBusyError):
        return "gpu_busy", str(exc)
    if isinstance(exc, PathConfigError):
        return "path_config", (
            "The jobs directory differs from the repository default; "
            "start the backend from src/backend or export an absolute WSI_JOBS_DIR."
        )

    table: list[tuple[type[BaseException], str]] = [
        (EncoderUnavailableError, "encoder_unavailable"),
        (UnknownEncoderError, "encoder_unavailable"),
        (ModelNotFoundError, "model_unavailable"),
        (IncompatibleCheckpointError, "incompatible_model"),
        (CheckpointError, "invalid_checkpoint"),
        (StaleManifestError, "stale_patch_manifest"),
        (EmptyManifestError, "empty_patch_manifest"),
        (PatchManifestError, "invalid_patch_manifest"),
        (ExtractionOOMError, "cuda_out_of_memory"),
        (DeviceUnavailableError, "device_unavailable"),
        (PrecisionError, "invalid_precision"),
        (FeatureCacheBusyError, "feature_cache_busy"),
        (FeatureCacheError, "feature_cache_error"),
        (EmptyBagError, "empty_bag"),
    ]
    for exc_type, code in table:
        if isinstance(exc, exc_type):
            return code, str(exc)
    try:
        import openslide

        if isinstance(exc, openslide.OpenSlideError):
            return "slide_unreadable", "The slide file could not be read by OpenSlide."
    except ImportError:  # pragma: no cover
        pass
    if isinstance(exc, (FileNotFoundError, PermissionError)):
        return "file_unavailable", "A required file is missing or unreadable."
    return "internal_error", f"Unexpected worker error ({type(exc).__name__}); see the worker log."


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run one WSI AI job.")
    parser.add_argument("--db", required=True, type=Path)
    parser.add_argument("--job-id", required=True)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    store = JobStore(args.db)
    job = store.get(args.job_id)
    if job is None or job.status != STATUS_RUNNING:
        logger.error("Job %s is not claimed for execution (status=%s).", args.job_id, job and job.status)
        return 2
    store.set_worker_pid(job.job_id, os.getpid())
    logger.info("Worker %d running %s job %s for %s", os.getpid(), job.job_type, job.job_id, job.slide_id)
    try:
        from wsi_ai.runtime.gpu_lease import DEFAULT_MIN_FREE_BYTES
        from wsi_ai.runtime.gpu_session import gpu_session
        from wsi_ai.runtime.paths import worker_gpu_lock_path

        lock_path = worker_gpu_lock_path(args.db)  # D-49 guard, before any GPU work
        progress = ThrottledProgress(store, job.job_id)
        if job.job_type in JOB_TYPES:
            spec = job.spec
            with gpu_session(
                device=spec["extraction"]["device"],
                mode="on",
                holder_kind="job",
                holder_id=job.job_id,
                purpose=job.job_type,
                job_type=job.job_type,
                wait_s=spec.get("gpu_lease_wait_s", 1800),
                ollama_host=spec.get("ollama_host"),
                min_free_bytes=spec.get("min_free_vram_bytes", DEFAULT_MIN_FREE_BYTES),
                lock_path=lock_path,
                on_wait=lambda _holder: progress("waiting_gpu", 0, 1),
                on_stage=lambda stage: progress(stage, 0, 1),
            ):
                result = run_job(job, progress)
        else:
            result = run_job(job, progress)
    except BaseException as exc:  # noqa: BLE001 - every failure must be recorded
        code, message = classify_error(exc)
        logger.error("Job %s failed [%s]: %s\n%s", job.job_id, code, message, traceback.format_exc())
        store.fail(job.job_id, code, message)
        return 1
    finally:
        try:
            from wsi_ai.runtime.device import release_cuda_memory

            release_cuda_memory()
        except Exception:
            pass
    store.complete(job.job_id, result)
    logger.info("Job %s completed.", job.job_id)
    return 0


if __name__ == "__main__":
    sys.exit(main())
