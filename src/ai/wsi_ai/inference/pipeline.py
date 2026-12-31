"""End-to-end WSI-level inference, callable without FastAPI.

Steps:
 1. Validate slide identity/version against the Phase 2 patch manifest.
 2. Load the checkpoint contract from the trusted registry and check that the
    manifest's patch definition matches what the model was trained on.
 3. Verify the installed encoder weights (SHA-256) and preprocessing match the
    checkpoint — without loading the network.
 4. Reuse the compatible feature caches, one per ``contract.encoders`` part (a 1.0
    checkpoint is one part); only the missing parts' encoders are loaded and
    extracted, in one ``extract_features_multi`` pass when there are several parts.
 5. Load the MIL model, check all part manifests together
    (``predictor.validate_parts``), concatenate the parts in contract order and
    predict on the full bag.
 6. Persist the result (JSON) and attention values (HDF5 schema 1.1, aligned with
    manifest rows, with the exact per-patch class contribution, the logits and, for
    channel attention, the per-branch gate mean) atomically.

Results are keyed by a deterministic ``inference_id`` (the ordered part feature
caches + model weights), so repeating a request reuses the stored result.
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

from wsi_ai.features.encoder import (
    EncoderConfig,
    EncoderUnavailableError,
    UnsupportedPreprocessingError,
    load_encoder,
)
from wsi_ai.features.encoder_specs import encoder_availability, get_encoder_spec
from wsi_ai.features.extractor import (
    FeatureExtractionConfig,
    ProgressCallback,
    StaleManifestError,
    extract_features,
    extract_features_multi,
)
from wsi_ai.features.feature_store import FeatureCacheIdentity, find_feature_cache
from wsi_ai.imaging.patch_manifest import atomic_publish_dir, load_patch_manifest
from wsi_ai.inference.predictor import MILPredictor
from wsi_ai.inference.results import (
    ATTENTION_SCHEMA_VERSION,
    ATTN_ATTENTION,
    ATTN_CHANNEL_GATE_MEAN,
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
from wsi_ai.models.coords import CoordinateGridError, coords_for_cache
from wsi_ai.models.model_registry import ModelRegistry
from wsi_ai.runtime.device import DeviceUnavailableError, release_cuda_memory, resolve_device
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
    problems = check_patch_compatibility(contract, manifest.extraction_config)
    if problems:
        raise IncompatibleCheckpointError(
            f"Model '{contract.model_id}' was trained on differently defined patches: " + "; ".join(problems)
        )

    # D-19: the parts of the bag are ``contract.encoders`` in contract order (a 1.0 checkpoint is normalised to
    # one part). Encoder compatibility is checked per part from its spec + weights checksum without loading
    # any network; networks are only loaded for the parts whose feature cache is missing.
    parts = list(contract.encoders or [])
    if not parts:
        raise IncompatibleCheckpointError(f"Model '{contract.model_id}' declares no encoder.")
    multi = len(parts) >= 2
    specs = []
    identities = []
    for k, part in enumerate(parts):
        prefix = f"part {k} ({part.get('role')}): " if multi else ""
        spec = get_encoder_spec(part["encoder_id"])
        availability = encoder_availability(spec, request.encoder_weights_dir)
        if not availability["available"]:
            raise EncoderUnavailableError(prefix + str(availability["reason"]))
        if availability["weights_sha256"] != part["encoder_weights_sha256"]:
            raise IncompatibleCheckpointError(
                prefix + "Installed encoder weights differ from the weights used in training."
            )
        if spec.preprocessing.fingerprint() != part["preprocessing_fingerprint"]:
            raise IncompatibleCheckpointError(
                prefix + "Encoder preprocessing differs from the preprocessing used in training."
            )
        specs.append(spec)
        identities.append(
            FeatureCacheIdentity.build(
                manifest,
                encoder_id=spec.encoder_id,
                encoder_version=spec.encoder_version,
                encoder_weights_sha256=availability["weights_sha256"],
                preprocessing_fingerprint=spec.preprocessing.fingerprint(),
            )
        )

    device = resolve_device(request.extraction.device)
    entries: list[Any] = [
        find_feature_cache(
            request.processed_dir, identity,
            expected_patch_count=manifest.patch_count, expected_dim=spec.embedding_dim,
        )
        for spec, identity in zip(specs, identities, strict=True)
    ]
    cache_hits = [entry is not None for entry in entries]
    missing = [k for k, hit in enumerate(cache_hits) if not hit]
    if missing and multi:
        # D-19 step 3 / 08 D-20: one pass over several encoders needs the torch resize backend (or no resize);
        # refused before any encoder is loaded or any patch is read.
        for k in missing:
            prep = specs[k].preprocessing
            if prep.resize_to is not None and prep.resize_backend != "torch":
                raise UnsupportedPreprocessingError(
                    f"part {k} ({parts[k].get('role')}): encoder '{specs[k].encoder_id}' resizes with "
                    f"resize_backend={prep.resize_backend!r}; the multi-encoder path only supports "
                    "resize_backend='torch' (or no resize)."
                )
    # The same rule as the feature-extraction job (R-26): "auto" never means hours of ViT/ConvNeXt work on the CPU.
    if (
        missing
        and not device.is_cuda
        and (request.extraction.device or "auto").lower() == "auto"
        and any(specs[k].library in ("timm", "transformers") for k in missing)
    ):
        raise DeviceUnavailableError(
            "CUDA is not available; set device=cpu explicitly to run the timm/transformers encoders on the CPU."
        )
    if missing:
        if progress:
            progress("loading_encoder", 0, manifest.patch_count)
        if not multi:
            encoder = load_encoder(EncoderConfig(specs[0].encoder_id, request.encoder_weights_dir), device)
            try:
                entries[0] = extract_features(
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
        else:
            loaded: list[Any] = []
            try:
                for k in missing:
                    loaded.append(load_encoder(EncoderConfig(specs[k].encoder_id, request.encoder_weights_dir), device))
                outcomes = extract_features_multi(
                    slide_path=request.slide_path,
                    current_slide_version=current_version,
                    manifest=manifest,
                    encoders=loaded,
                    processed_dir=request.processed_dir,
                    config=request.extraction,
                    progress=progress,
                )
            finally:
                del loaded
                release_cuda_memory()
            for k, outcome in zip(missing, outcomes, strict=True):
                entries[k] = outcome.entry
                cache_hits[k] = outcome.cache_hit

    feature_ids = [entry.feature_id for entry in entries]
    key = bag_feature_key(feature_ids)
    inference_id = compute_inference_id(key, contract.model_id, contract.weights_sha256 or "")
    existing = load_inference_result(request.processed_dir, request.slide_id, inference_id)
    if existing is not None:
        if progress:
            progress("result_reused", manifest.patch_count, manifest.patch_count)
        return existing | {"reused_existing_result": True}

    first = entries[0]
    if progress:
        progress("mil_inference", 0, first.patch_count)
    predictor = MILPredictor.from_registry(
        registry, contract.model_id, device, instance_chunk_size=request.instance_chunk_size
    )
    # One check over ALL part manifests (D-15): same slide / version / extraction / patch table and each part
    # against its own contract entry. Parts from different extractions are refused here, never concatenated.
    predictor.validate_parts([entry.manifest for entry in entries])
    arrays = [entry.load_embeddings() for entry in entries]
    rows = {int(a.shape[0]) for a in arrays} | {entry.patch_count for entry in entries}
    if rows != {manifest.patch_count}:
        raise IncompatibleCheckpointError(
            f"Model '{contract.model_id}': feature parts do not have the same row count as the patch table "
            f"({sorted(rows)} vs {manifest.patch_count}); they cannot be concatenated into one bag."
        )
    embeddings = arrays[0] if len(arrays) == 1 else np.concatenate(arrays, axis=1)
    del arrays
    # Coords only when the loaded model needs them (19-08 principle): v1 ABMIL/dual-path
    # have requires_coords False, so v1 inference never reads a stride. A model that
    # requires coords and cannot get them fails loudly, never falls back.
    coords = None
    if bool(getattr(predictor.model, "requires_coords", False)):
        try:
            coords_np = coords_for_cache(first)
        except CoordinateGridError:
            raise
        if coords_np.shape[0] != manifest.patch_count:
            raise IncompatibleCheckpointError(
                f"Model '{contract.model_id}': coords have {coords_np.shape[0]} rows, "
                f"patch table has {manifest.patch_count}; cannot align them."
            )
        coords = coords_np
    t0 = time.perf_counter()
    prediction = predictor.predict(embeddings, coords=coords, return_contributions=True, return_instance_stats=True)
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
        # Legacy 1.0 keys describe part 0; ``feature_cache_hit`` is true only when every part was a cache hit.
        "encoder_id": first.identity["encoder_id"],
        "encoder_version": first.identity["encoder_version"],
        "encoder_category": first.manifest.get("encoder", {}).get("category"),
        "feature_cache_id": first.feature_id,
        "feature_cache_hit": all(cache_hits),
        # 1.1 keys (D-21): one entry per contract part, in contract order.
        "encoder_ids": [entry.identity["encoder_id"] for entry in entries],
        "feature_cache_ids": feature_ids,
        "feature_cache_hits": list(cache_hits),
        "bag_feature_key": key,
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
        "patch_count": first.patch_count,
        "attention_available": True,
        "device": device.to_dict(),
        "runtime": {
            "total_seconds": round(time.perf_counter() - started, 3),
            "mil_inference_seconds": round(mil_seconds, 4),
            "feature_extraction": _feature_extraction_runtime(entries, cache_hits),
        },
        "pipeline_version": INFERENCE_PIPELINE_VERSION,
        "disclaimer": DISCLAIMER,
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    _write_result(request.processed_dir, request.slide_id, inference_id, result, first, prediction, contract)
    if progress:
        progress("completed", first.patch_count, first.patch_count)
    return result


def _feature_extraction_runtime(entries, cache_hits) -> dict[str, Any] | None:
    """Runtime block of the pass that computed the missing parts; None when every part was a cache hit."""
    for entry, hit in zip(entries, cache_hits, strict=True):
        if not hit:
            return entry.manifest.get("runtime")
    return None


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


def _branch_roles(contract) -> list[str]:
    roles = (contract.model_config or {}).get("branch_roles")
    if isinstance(roles, (list, tuple)) and roles:
        return [str(role) for role in roles]
    return [str(part.get("role")) for part in (contract.encoders or [])]


def _write_result(
    processed_dir: Path, slide_id: str, inference_id: str, result: dict[str, Any], entry, prediction, contract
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
            gate = prediction.instance_stats.get(ATTN_CHANNEL_GATE_MEAN)
            if gate is not None:
                gate_ds = f.create_dataset(ATTN_CHANNEL_GATE_MEAN, data=np.asarray(gate, dtype=np.float32))
                gate_ds.attrs["branch_roles"] = json.dumps(_branch_roles(contract))
                gate_ds.attrs["note"] = "channel-gate summary, not importance; association only"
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
