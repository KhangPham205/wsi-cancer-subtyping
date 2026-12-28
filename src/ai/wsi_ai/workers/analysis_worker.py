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
import importlib
import logging
import os
import signal
import sys
import time
import traceback
from pathlib import Path
from typing import Any

from wsi_ai.runtime.gpu_lease import GpuBusyError
from wsi_ai.runtime.paths import PathConfigError
from wsi_ai.workers.errors import ReportRendererUnavailableError
from wsi_ai.workers.job_kinds import (
    JOB_FEATURE_EXTRACTION,
    JOB_INFERENCE,
    JOB_REPORT_PDF,
    JOB_TYPES,
    YIELD_MIN_PRIORITY,
    get_job_kind,
    kinds_for_lane,
)
from wsi_ai.workers.job_store import STATUS_QUEUED, STATUS_RUNNING, JobRecord, JobStore

logger = logging.getLogger("wsi_ai.worker")

#: Re-exported for compatibility (the registry in ``job_kinds`` is canonical).
__all__ = [
    "JOB_FEATURE_EXTRACTION",
    "JOB_INFERENCE",
    "JOB_TYPES",
    "ThrottledProgress",
    "run_job",
    "run_feature_extraction_job",
    "run_inference_job",
    "classify_error",
    "main",
]


class ThrottledProgress:
    """Write progress to the job store at most every ``interval`` seconds."""

    def __init__(self, store: JobStore, job_id: str, interval: float = 0.5) -> None:
        self.store = store
        self.job_id = job_id
        self.interval = interval
        self._last = 0.0
        self._last_stage: str | None = None

    def __call__(
        self,
        stage: str,
        done: int | None,
        total: int | None,
        message: str | None = None,
    ) -> None:
        # None-safe (D-12): the completion check runs only when both values
        # are ints (the 13 D-59 stage contract passes None, e.g.
        # ``loading_model (None, None)`` and ``generating (tokens_out, None)``).
        now = time.monotonic()
        finished = (
            isinstance(done, int)
            and isinstance(total, int)
            and not isinstance(done, bool)
            and not isinstance(total, bool)
            and done >= total
        )
        if stage != self._last_stage or finished or now - self._last >= self.interval:
            self.store.update_progress(self.job_id, stage, done, total, message)
            self._last = now
            self._last_stage = stage


def run_job(job: JobRecord, progress) -> dict[str, Any]:
    """Dispatch through the registry runner string (D-09).

    Calls ``fn({**job.spec, "_job_id": job.job_id}, progress)``; the stored
    ``spec_json`` is unchanged and legacy runners ignore the reserved
    ``_job_id`` key.  Unknown kinds raise :class:`UnknownJobKindError`.
    """
    kind = get_job_kind(job.job_type)
    module_name, _, func_name = kind.runner.partition(":")
    try:
        module = importlib.import_module(module_name)
    except ModuleNotFoundError as exc:
        if kind.name == JOB_REPORT_PDF and str(getattr(exc, "name", "") or "").startswith(
            ("wsi_ai.reporting", "weasyprint")
        ):
            raise ReportRendererUnavailableError(
                "The PDF renderer is not available in this build."
            ) from exc
        raise
    try:
        func = getattr(module, func_name)
    except AttributeError as exc:
        if kind.name == JOB_REPORT_PDF:
            raise ReportRendererUnavailableError(
                "The PDF renderer is not available in this build."
            ) from exc
        raise
    return func({**job.spec, "_job_id": job.job_id}, progress)


def run_feature_extraction_job(spec: dict[str, Any], progress) -> dict[str, Any]:
    """Extract every encoder of one extraction in a single pass (D-26, D-27).

    Order: slide/manifest checks, then specs, availability, torch-free identities and cache hits for *all*
    encoder ids, then (only when something is missing) the device, the missing encoders and one
    ``extract_features_multi`` call. The GPU order (lease, Ollama unload, headroom) is the central
    ``_run_with_lease`` in ``main()``; this function never arbitrates the GPU itself (F-01).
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
        # A ViT-L on the CPU is a perf cliff for the timm and the transformers
        # encoders alike (R-26 spirit): refusing auto is honest, a silent CPU
        # fallback is not. Phikon-v2 is the transformers-library encoder (20D-D5).
        if (config.device or "auto").lower() == "auto" and any(
            parts[i][0].library in ("timm", "transformers") for i in missing
        ):
            import torch

            if not torch.cuda.is_available():  # never a silent CPU fallback for these encoders (R-26)
                raise DeviceUnavailableError(
                    "CUDA is not available; set device=cpu explicitly to run the timm/transformers encoders on the CPU."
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


def _legacy_error_table() -> list[tuple[type[BaseException], str]]:
    """The legacy mapping in its historical order, built from imported modules only (D-10 step 3).

    A class whose module was never imported cannot have been raised, so it is
    skipped instead of imported (importing would pull torch into torch-free
    processes).  Subclass entries stay first, exactly as before.
    """
    table: list[tuple[type[BaseException], str]] = []

    def add(modname: str, classname: str, code: str) -> None:
        module = sys.modules.get(modname)
        cls = getattr(module, classname, None) if module is not None else None
        if isinstance(cls, type):
            table.append((cls, code))

    add("wsi_ai.features.encoder", "EncoderUnavailableError", "encoder_unavailable")
    add("wsi_ai.features.encoder_specs", "UnknownEncoderError", "encoder_unavailable")
    add("wsi_ai.models.model_registry", "ModelNotFoundError", "model_unavailable")
    add("wsi_ai.models.checkpoint", "IncompatibleCheckpointError", "incompatible_model")
    add("wsi_ai.models.checkpoint", "CheckpointError", "invalid_checkpoint")
    add("wsi_ai.features.extractor", "StaleManifestError", "stale_patch_manifest")
    add("wsi_ai.features.extractor", "EmptyManifestError", "empty_patch_manifest")
    add("wsi_ai.imaging.patch_manifest", "PatchManifestError", "invalid_patch_manifest")
    add("wsi_ai.features.extractor", "ExtractionOOMError", "cuda_out_of_memory")
    add("wsi_ai.runtime.device", "DeviceUnavailableError", "device_unavailable")
    add("wsi_ai.runtime.device", "PrecisionError", "invalid_precision")
    add("wsi_ai.features.feature_store", "FeatureCacheBusyError", "feature_cache_busy")
    add("wsi_ai.features.feature_store", "FeatureCacheError", "feature_cache_error")
    add("wsi_ai.models.abmil", "EmptyBagError", "empty_bag")
    return table


#: The legacy path_config message, preserved byte-for-byte (D-10).
_LEGACY_PATH_CONFIG_MESSAGE = (
    "The jobs directory differs from the repository default; "
    "start the backend from src/backend or export an absolute WSI_JOBS_DIR."
)


def classify_error(exc: BaseException, *, torch_free: bool = False) -> tuple[str, str]:
    """Map an exception to a stable error code and a user-safe message.

    Locked 6-step order (D-10): the ``error_code`` attribute, the generation
    mapper (only if already imported), the legacy table (built from imported
    modules only), openslide (only if already imported), file errors, then
    ``internal_error``.  The legacy ``gpu_busy``/``path_config`` heads keep
    their historical messages; for torch-free kinds the message is always the
    fixed ``PUBLIC_MESSAGES[code]`` (type-plus-frames-only logging at the
    call site, never ``str(exc)``).
    """
    from wsi_ai.workers.errors import KNOWN_ERROR_CODES, PUBLIC_MESSAGES

    code: str | None = None
    message: str | None = None
    if isinstance(exc, GpuBusyError):
        code, message = "gpu_busy", str(exc)
    elif isinstance(exc, PathConfigError):
        code, message = "path_config", _LEGACY_PATH_CONFIG_MESSAGE
    else:
        attr = getattr(exc, "error_code", None)
        if isinstance(attr, str) and attr in KNOWN_ERROR_CODES:
            code = attr
            message = getattr(exc, "reason", None) or str(exc) or PUBLIC_MESSAGES[code]
        if code is None and "wsi_ai.generation.errors" in sys.modules:
            from wsi_ai.generation.errors import error_code_for

            pair = error_code_for(exc)
            if pair is not None:
                code, message = pair
        if code is None:
            for exc_type, table_code in _legacy_error_table():
                if isinstance(exc, exc_type):
                    code, message = table_code, str(exc)
                    break
        if code is None and "openslide" in sys.modules:
            openslide = sys.modules["openslide"]
            openslide_error = getattr(openslide, "OpenSlideError", None)
            if isinstance(openslide_error, type) and isinstance(exc, openslide_error):
                code, message = "slide_unreadable", "The slide file could not be read by OpenSlide."
        if code is None and isinstance(exc, (FileNotFoundError, PermissionError)):
            code, message = "file_unavailable", "A required file is missing or unreadable."
        if code is None:
            code, message = (
                "internal_error",
                f"Unexpected worker error ({type(exc).__name__}); see the worker log.",
            )
    if torch_free:
        message = PUBLIC_MESSAGES[code]
    assert message is not None
    return code, message


class _JobDeferred(Exception):
    """Raised from the lease ``on_wait`` hook when a low-priority job yields (D-13)."""


def _waiting_gpu_message(holder) -> str:
    """The ``waiting_gpu`` message: holder progress renders only here (D-12).

    Null holder progress can never reach a comparison: it renders as the bare
    purpose line.
    """
    if holder is None:
        return "GPU in use: unknown holder"
    progress = getattr(holder, "progress", None) or {}
    done = progress.get("done") if isinstance(progress, dict) else None
    total = progress.get("total") if isinstance(progress, dict) else None
    if (
        isinstance(done, (int, float))
        and isinstance(total, (int, float))
        and not isinstance(done, bool)
        and not isinstance(total, bool)
    ):
        return f"GPU in use: {holder.purpose} ({done}/{total})"
    return f"GPU in use: {holder.purpose}"


def _high_priority_gpu_waiting(store: JobStore, job_id: str) -> bool:
    """A queued gpu-lane job at or above the yield threshold, other than self (D-13)."""
    queued = store.active_jobs(
        kinds_for_lane("gpu"), min_priority=YIELD_MIN_PRIORITY, statuses=(STATUS_QUEUED,)
    )
    return any(job.job_id != job_id for job in queued)


def _targets_cuda(device: str) -> bool:
    """Explicit CUDA, or ``auto`` with CUDA available (no CUDA context created)."""
    if device == "cuda" or (device.startswith("cuda:") and device[5:].isdigit()):
        return True
    if device == "auto":
        import torch  # noqa: PLC0415 - torch kinds only; is_available creates no context (R-26)

        return bool(torch.cuda.is_available())
    return False


def _unload_and_headroom(job: JobRecord, progress) -> tuple[bool, Any]:
    """R-26 order for ``unloads_ollama`` kinds: unload, then headroom (D-14).

    Runs after the lease is taken and before the runner's CUDA init.  Returns
    ``(policy_set, previous_policy)`` for the post-init VRAM policy the caller
    restores.  Unreachable Ollama logs ``ollama_unreachable_skip_unload`` and
    continues (nothing can be loaded); short headroom raises ``gpu_busy``
    before any CUDA context exists.  Never a CPU fallback.
    """
    from wsi_ai.runtime.gpu_lease import (
        DEFAULT_MIN_FREE_BYTES,
        check_cuda_headroom,
        resolve_ollama_host,
        unload_ollama_models,
    )

    spec = job.spec
    progress("unloading_llm", None, None)
    host = resolve_ollama_host(spec.get("ollama_host"))
    report = unload_ollama_models(host)
    if not report.reachable:
        logger.info("ollama_unreachable_skip_unload")
    progress("checking_vram", None, None)
    device = str((spec.get("extraction") or {}).get("device", "auto"))
    if device == "cpu" or not _targets_cuda(device):
        return False, None
    required = int(spec.get("min_free_vram_bytes") or DEFAULT_MIN_FREE_BYTES)
    check_cuda_headroom(required)
    from wsi_ai.runtime.device import get_cuda_headroom_policy, set_cuda_headroom_policy

    previous = get_cuda_headroom_policy()
    set_cuda_headroom_policy(required)
    return True, previous


def _run_with_lease(store: JobStore, job: JobRecord, kind, progress, lock_path: Path):
    """Hold the central lease around the runner with deferral (D-13, D-14).

    The lease is taken here in ``main()`` for every gpu-lane job, after the
    claimed check and before ``run_job``; the D-49 jobs-dir guard stays first
    (it runs in ``main()`` before this helper).  Low-priority jobs defer
    (requeue plus ``_JobDeferred``) while a live CLI holder runs and a queued
    gpu-lane job at or above the yield threshold waits.
    """
    from wsi_ai.runtime.gpu_lease import GpuLease

    spec = job.spec
    lease = GpuLease(
        lock_path,
        holder_kind="job",
        holder_id=job.job_id,
        purpose=job.job_type,
        job_type=job.job_type,
    )

    def on_wait(holder) -> None:
        progress("waiting_gpu", None, None, _waiting_gpu_message(holder))
        if (
            kind.priority < YIELD_MIN_PRIORITY
            and holder is not None
            and holder.holder_kind == "cli"
            and _high_priority_gpu_waiting(store, job.job_id)
        ):
            if store.requeue(job.job_id, "deferred to a higher-priority job"):
                raise _JobDeferred(job.job_id)

    lease.acquire(timeout_s=float(spec.get("gpu_lease_wait_s") or 1800), on_wait=on_wait)
    policy_set = False
    previous_policy = None
    try:
        if kind.unloads_ollama:
            policy_set, previous_policy = _unload_and_headroom(job, progress)
        return run_job(job, progress)
    finally:
        try:
            if policy_set:
                from wsi_ai.runtime.device import set_cuda_headroom_policy

                set_cuda_headroom_policy(previous_policy)
        finally:
            lease.release()


class _Terminated(BaseException):
    """SIGTERM (cancel or backend shutdown), raised so that every ``finally`` runs: temporary files go, the lease is released."""


def _on_sigterm(_signum, _frame) -> None:
    signal.signal(signal.SIGTERM, signal.SIG_IGN)  # the clean-up below must not be interrupted by a second one
    raise _Terminated()


def _log_finished(code: int) -> None:
    logger.info("job_finished code=%d torch_loaded=%s", code, "torch" in sys.modules)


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
        _log_finished(2)
        return 2
    previous_handler = signal.signal(signal.SIGTERM, _on_sigterm)
    store.set_worker_pid(job.job_id, os.getpid())
    logger.info("Worker %d running %s job %s for %s", os.getpid(), job.job_type, job.job_id, job.slide_id)
    progress = ThrottledProgress(store, job.job_id)
    kind = None
    try:
        from wsi_ai.runtime.paths import worker_gpu_lock_path

        lock_path = worker_gpu_lock_path(args.db)  # D-49 guard, before any GPU work
        kind = get_job_kind(job.job_type)
        if kind.holds_gpu_lease:
            result = _run_with_lease(store, job, kind, progress, lock_path)
        else:
            result = run_job(job, progress)
    except _JobDeferred:
        logger.info("job_deferred job_id=%s reason=deferred to a higher-priority job", job.job_id)
        _log_finished(0)
        return 0
    except _Terminated:
        # Whoever sent the signal records why (``cancelled`` or ``interrupted``); the dispatcher covers an outside kill.
        logger.info("Job %s was terminated.", job.job_id)
        _log_finished(1)
        return 1
    except BaseException as exc:  # noqa: BLE001 - every failure must be recorded
        torch_free = kind.torch_free if kind is not None else False
        code, message = classify_error(exc, torch_free=torch_free)
        if torch_free:
            logger.error(
                "Job %s failed [%s]: %s\n%s",
                job.job_id, code, type(exc).__name__,
                "".join(traceback.format_tb(exc.__traceback__)),
            )
        else:
            logger.error("Job %s failed [%s]: %s\n%s", job.job_id, code, message, traceback.format_exc())
        store.fail(job.job_id, code, message)
        _log_finished(1)
        return 1
    finally:
        signal.signal(signal.SIGTERM, previous_handler)
        if "torch" in sys.modules:
            try:
                from wsi_ai.runtime.device import release_cuda_memory

                release_cuda_memory()
            except Exception:
                pass
    store.complete(job.job_id, result)
    logger.info("Job %s completed.", job.job_id)
    _log_finished(0)
    return 0


if __name__ == "__main__":
    sys.exit(main())
