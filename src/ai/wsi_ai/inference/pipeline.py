"""End-to-end WSI-level inference, callable without FastAPI.

Steps:
 1. Validate slide identity/version against the Phase 2 patch manifest.
 2. Load the checkpoint contract from the trusted registry and check that the
    manifest's patch definition matches what the model was trained on.
 3. Verify the installed encoder weights (SHA-256) and preprocessing match the
    checkpoint — without loading the network.
 4. Reuse the compatible feature cache; only on a miss load the encoder and
    extract the missing features.
 5. Load the MIL model, verify feature compatibility, predict on the full bag.
 6. Persist the result (JSON) and attention values (HDF5 schema 1.1, aligned with
    manifest rows, with the exact per-patch class contribution and the logits)
    atomically.

Results are keyed by a deterministic ``inference_id`` (feature cache + model
weights), so repeating a request reuses the stored result.
"""

from __future__ import annotations

import json
import shutil
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from wsi_ai.features.encoder import EncoderConfig, EncoderUnavailableError, load_encoder
from wsi_ai.features.encoder_specs import encoder_availability, get_encoder_spec
from wsi_ai.features.extractor import (
    FeatureExtractionConfig,
    ProgressCallback,
    StaleManifestError,
    extract_features,
)
from wsi_ai.features.feature_store import FeatureCacheIdentity, find_feature_cache
from wsi_ai.imaging.patch_manifest import atomic_publish_dir, load_patch_manifest
from wsi_ai.inference.predictor import MILPredictor
from wsi_ai.inference.results import (
    ATTENTION_SCHEMA_VERSION,
    ATTN_ATTENTION,
    ATTN_CLASS_CONTRIBUTION,
    ATTN_LOGITS,
    INFERENCE_ATTENTION,
    INFERENCE_PIPELINE_VERSION,
    INFERENCE_RESULT,
    bag_feature_key,
    compute_inference_id,
    inference_dir,
    load_inference_result,
)
from wsi_ai.models.checkpoint import IncompatibleCheckpointError, check_patch_compatibility
from wsi_ai.models.model_registry import ModelRegistry
from wsi_ai.runtime.device import release_cuda_memory, resolve_device
from wsi_ai.slide_identity import slide_file_version

DISCLAIMER = (
    "Research software output from a machine-learning model. Not a clinical "
    "diagnosis; attention values are not validated explanations."
)


@dataclass(frozen=True)
class SlideInferenceRequest:
    slide_id: str
    slide_path: Path
    extraction_dir: Path
    model_id: str
    processed_dir: Path
    models_dir: Path
    encoder_weights_dir: Path
    extraction: FeatureExtractionConfig = FeatureExtractionConfig()
    allow_synthetic_models: bool = False
    instance_chunk_size: int = 16384


def run_slide_inference(request: SlideInferenceRequest, progress: ProgressCallback | None = None) -> dict[str, Any]:
    started = time.perf_counter()
    current_version = slide_file_version(request.slide_path)
    manifest = load_patch_manifest(request.extraction_dir)
    if manifest.slide_id != request.slide_id:
        raise ValueError("Patch manifest belongs to a different slide.")
    if manifest.slide_version != current_version:
        raise StaleManifestError(
            f"Slide {request.slide_id} changed since patch manifest {manifest.extraction_id} was created."
        )

    registry = ModelRegistry(request.models_dir, allow_synthetic=request.allow_synthetic_models)
    contract = registry.load_contract(request.model_id)
    if len(contract.encoders or []) >= 2:
        # D-25: multi-encoder (multi-part) inference arrives with the dual-path model (Phase 9).
        raise IncompatibleCheckpointError("Multi-encoder inference is not available in this version.")
    problems = check_patch_compatibility(contract, manifest.extraction_config)
    if problems:
        raise IncompatibleCheckpointError(
            f"Model '{contract.model_id}' was trained on differently defined patches: " + "; ".join(problems)
        )

    # Encoder compatibility is checked from its spec + weights checksum without
    # loading the network; the network is only loaded on a feature-cache miss.
    spec = get_encoder_spec(contract.encoder["encoder_id"])
    availability = encoder_availability(spec, request.encoder_weights_dir)
    if not availability["available"]:
        raise EncoderUnavailableError(availability["reason"])
    if availability["weights_sha256"] != contract.encoder["encoder_weights_sha256"]:
        raise IncompatibleCheckpointError("Installed encoder weights differ from the weights used in training.")
    if spec.preprocessing.fingerprint() != contract.encoder["preprocessing_fingerprint"]:
        raise IncompatibleCheckpointError("Encoder preprocessing differs from the preprocessing used in training.")

    device = resolve_device(request.extraction.device)
    identity = FeatureCacheIdentity.build(
        manifest,
        encoder_id=spec.encoder_id,
        encoder_version=spec.encoder_version,
        encoder_weights_sha256=availability["weights_sha256"],
        preprocessing_fingerprint=spec.preprocessing.fingerprint(),
    )
    entry = find_feature_cache(
        request.processed_dir, identity,
        expected_patch_count=manifest.patch_count, expected_dim=spec.embedding_dim,
    )
    cache_hit = entry is not None
    if entry is None:
        if progress:
            progress("loading_encoder", 0, manifest.patch_count)
        encoder = load_encoder(EncoderConfig(spec.encoder_id, request.encoder_weights_dir), device)
        try:
            entry = extract_features(
                slide_path=request.slide_path,
                current_slide_version=current_version,
                manifest=manifest,
                encoder=encoder,
                processed_dir=request.processed_dir,
                config=request.extraction,
                progress=progress,
            ).entry
        finally:
            del encoder
            release_cuda_memory()

    inference_id = compute_inference_id(
        bag_feature_key([entry.feature_id]), contract.model_id, contract.weights_sha256 or ""
    )
    existing = load_inference_result(request.processed_dir, request.slide_id, inference_id)
    if existing is not None:
        if progress:
            progress("result_reused", manifest.patch_count, manifest.patch_count)
        return existing | {"reused_existing_result": True}

    if progress:
        progress("mil_inference", 0, entry.patch_count)
    predictor = MILPredictor.from_registry(
        registry, contract.model_id, device, instance_chunk_size=request.instance_chunk_size
    )
    predictor.validate_parts([entry.manifest])
    embeddings = entry.load_embeddings()
    t0 = time.perf_counter()
    prediction = predictor.predict(embeddings, return_contributions=True, return_instance_stats=True)
    mil_seconds = time.perf_counter() - t0
    del embeddings
    release_cuda_memory()

    calibration_block, calibrated_probs = _calibrated_outputs(contract, prediction)
    result = {
        "inference_id": inference_id,
        "status": "completed",
        "slide_id": request.slide_id,
        "slide_version": current_version,
        "extraction_id": manifest.extraction_id,
        "task_id": contract.task.get("task_id"),
        "task_name": contract.task.get("task_name"),
        "model_id": contract.model_id,
        "model_version": contract.model_version,
        "model_architecture": contract.architecture,
        "model_provenance": contract.provenance,
        "encoder_id": entry.identity["encoder_id"],
        "encoder_version": entry.identity["encoder_version"],
        "encoder_category": entry.manifest.get("encoder", {}).get("category"),
        "feature_cache_id": entry.feature_id,
        "feature_cache_hit": cache_hit,
        # 1.1 keys (D-21): one entry per contract part, in contract order; the legacy keys above are part 0.
        "encoder_ids": [entry.identity["encoder_id"]],
        "feature_cache_ids": [entry.feature_id],
        "feature_cache_hits": [cache_hit],
        "bag_feature_key": bag_feature_key([entry.feature_id]),
        "model_fusion": (contract.model_config or {}).get("fusion"),
        "class_names": contract.class_names,
        "predicted_class": prediction.predicted_class,
        "predicted_index": prediction.predicted_index,
        "class_probabilities": prediction.class_probabilities(contract.class_names),
        "calibration": calibration_block,
        "calibrated_class_probabilities": calibrated_probs,
        "class_logits": {name: float(prediction.logits[i]) for i, name in enumerate(contract.class_names)},
        "has_class_contribution": prediction.class_contribution is not None,
        "class_contribution_residual_max": prediction.contribution_residual_max(),
        "attention_schema_version": ATTENTION_SCHEMA_VERSION,
        "patch_count": entry.patch_count,
        "attention_available": True,
        "device": device.to_dict(),
        "runtime": {
            "total_seconds": round(time.perf_counter() - started, 3),
            "mil_inference_seconds": round(mil_seconds, 4),
            "feature_extraction": None if cache_hit else entry.manifest.get("runtime"),
        },
        "pipeline_version": INFERENCE_PIPELINE_VERSION,
        "disclaimer": DISCLAIMER,
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    _write_result(request.processed_dir, request.slide_id, inference_id, result, entry, prediction)
    if progress:
        progress("completed", entry.patch_count, entry.patch_count)
    return result


def _calibrated_outputs(contract, prediction) -> tuple[dict[str, Any] | None, dict[str, float] | None]:
    """D-32: temperature-calibrated probabilities from the checkpoint contract, or (None, None).

    Never adds a ``calibrated`` flag; consumers decide calibrated-ness through ``results.model_confidence``.
    """
    calibration = contract.calibration
    if not isinstance(calibration, dict) or calibration.get("method") != "temperature":
        return None, None
    temperature = float(calibration["temperature"])
    cal = prediction.calibrated_probabilities(temperature)
    block = {"method": "temperature", "temperature": temperature, "source": "checkpoint"}
    return block, {name: float(cal[i]) for i, name in enumerate(contract.class_names)}


def _write_result(
    processed_dir: Path, slide_id: str, inference_id: str, result: dict[str, Any], entry, prediction
) -> None:
    import h5py

    final = inference_dir(processed_dir, slide_id, inference_id)
    final.parent.mkdir(parents=True, exist_ok=True)
    tmp = final.parent / f".{inference_id}.tmp-{uuid.uuid4().hex[:8]}"
    tmp.mkdir()
    try:
        table = entry.load_patch_table()
        with h5py.File(str(tmp / INFERENCE_ATTENTION), "w") as f:
            f.create_dataset(ATTN_ATTENTION, data=prediction.attention.astype(np.float32))
            f.create_dataset("patch_index", data=table["patch_index"])
            f.create_dataset("x_level0", data=table["x_level0"])
            f.create_dataset("y_level0", data=table["y_level0"])
            f.create_dataset("width_level0", data=table["width_level0"])
            f.create_dataset("height_level0", data=table["height_level0"])
            if prediction.class_contribution is not None:
                contribution = f.create_dataset(
                    ATTN_CLASS_CONTRIBUTION, data=prediction.class_contribution.astype(np.float32)
                )
                contribution.attrs["definition"] = "a_i*(W_c h_i + b_c); column sums equal the logits"
                contribution.attrs["logit_space"] = "raw (pre-temperature)"
                contribution.attrs["note"] = (
                    "Association with the model output, not localisation; not a clinical explanation."
                )
            f.create_dataset(ATTN_LOGITS, data=np.asarray(prediction.logits, dtype=np.float32))
            f.attrs["inference_id"] = inference_id
            f.attrs["note"] = "Softmax attention weights of the ABMIL model; not a clinical explanation."
            f.attrs["schema_version"] = ATTENTION_SCHEMA_VERSION
            f.attrs["pipeline_version"] = INFERENCE_PIPELINE_VERSION
            f.attrs["class_names"] = json.dumps(result["class_names"])
        (tmp / INFERENCE_RESULT).write_text(json.dumps(result, indent=2))
        atomic_publish_dir(tmp, final)
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
