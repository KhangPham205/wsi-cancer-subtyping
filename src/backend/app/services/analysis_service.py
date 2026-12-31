"""Phase 3 AI analysis orchestration (validation + job submission + status).

This service validates requests and reports status; the actual work (patch
streaming, encoding, MIL inference) is implemented once in ``wsi_ai`` and runs
in the background worker. It never imports PyTorch: feature-cache and
inference IDs are computed from metadata (manifest fingerprint, encoder spec,
weights checksum, checkpoint contract), so a finished result can be found or
a duplicate job detected before anything heavy starts.
"""

from __future__ import annotations

import logging
import math
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from wsi_ai.features.encoder_specs import (
    ENCODER_SPECS,
    EncoderSpec,
    encoder_availability,
    get_encoder_spec,
)
from wsi_ai.features.encoder_specs import (
    UnknownEncoderError as AiUnknownEncoderError,
)
from wsi_ai.features.feature_store import (
    FEATURE_ID_PATTERN,
    FeatureCacheIdentity,
    feature_job_key,
    find_feature_cache,
    list_feature_caches,
)
from wsi_ai.imaging.patch_manifest import (
    EXTRACTION_ID_PATTERN,
    PatchManifest,
    PatchManifestError,
    list_patch_manifests,
    load_patch_manifest,
)
from wsi_ai.inference.results import (
    INFERENCE_ID_PATTERN,
    bag_feature_key,
    compute_inference_id,
    format_confidence_percent,
    inference_dir,
    list_inference_results,
    load_inference_result,
)
from wsi_ai.models.checkpoint import (
    CHECKPOINT_JSON,
    PROVENANCE_SYNTHETIC,
    CheckpointError,
    check_patch_compatibility,
    read_contract,
)
from wsi_ai.models.model_registry import (
    MODEL_UNAVAILABLE_MESSAGE,
    ModelNotFoundError,
    ModelRegistry,
)
from wsi_ai.models import model_card
from wsi_ai.models.model_card import MODEL_CARD_FILE, load_model_card
from wsi_ai.workers.job_kinds import JOB_FEATURE_EXTRACTION, JOB_INFERENCE
from wsi_ai.workers.job_store import JOB_ID_PATTERN, JobRecord

from app.core.config import Settings
from app.errors import (
    EmptyPatchManifestError,
    EncoderUnavailableError,
    FeatureNotFoundError,
    IncompatibleModelError,
    InferenceNotFoundError,
    InvalidPatchManifestError,
    JobNotCancellableError,
    JobNotFoundError,
    ModelUnavailableError,
    PatchManifestNotFoundError,
    SlideNotFoundError,
    StaleInferenceError,
    StalePatchManifestError,
    UnknownEncoderError,
)
from app.schemas.analysis import (
    AnalysisStatusResponse,
    EncoderInfo,
    ExtractionOverrides,
    FeatureCacheInfo,
    FeatureExtractionRequest,
    FeatureStatusResponse,
    InferenceResult,
    InferenceStatusResponse,
    JobInfo,
    ModelInfo,
    PatchDataStatus,
    PatchExtractionSummary,
    PredictionRequest,
    ProcessingStatus,
)
from app.schemas.slides import SlideSummary
from app.schemas.tissue import ExtractionResolutionMode, PatchExtractionParams, TissueDetectionParams
from app.services.job_service import JobService
from app.services.patch_service import PatchService
from app.services.slide_manager import SlideManager
from app.services.slide_registry import SlideRecord, SlideRegistry
from app.services.tissue_service import TissueService

logger = logging.getLogger(__name__)

# Patches of the one-click analysis: the values the manual controls send (ProcessingPanel.tsx), so both reach the same
# extraction id and one never repeats the other's work.
ANALYZE_PATCHES_MPP = PatchExtractionParams(target_mpp_x=0.5, target_mpp_y=0.5, min_tissue_fraction=0.1)
ANALYZE_PATCHES_NATIVE = PatchExtractionParams(
    resolution_mode=ExtractionResolutionMode.NATIVE_LEVEL, native_level=0, min_tissue_fraction=0.1
)

_SLIDE_DIR_PATTERN = re.compile(r"^slide_[0-9a-f]{16}$")


@dataclass(frozen=True)
class FreshInference:
    """A completed inference that passed the freshness check (D-08): ids and resolved paths for its readers.

    ``record`` is the live slide record, ``result`` the stored ``result.json`` dict, ``inference_dir`` the directory
    holding ``result.json``/``attention.h5`` and ``manifest_dir`` the Phase 2 manifest the result was computed on.
    """

    slide_id: str
    record: SlideRecord
    result: dict[str, Any]
    inference_dir: Path
    manifest_dir: Path


class AnalysisService:
    def __init__(self, settings: Settings, registry: SlideRegistry, jobs: JobService) -> None:
        self.settings = settings
        self.registry = registry
        self.jobs = jobs
        self.processed_dir = settings.resolved_processed_dir
        self.models_dir = settings.resolved_models_dir
        self.encoder_weights_dir = settings.resolved_encoder_weights_dir
        self.model_registry = ModelRegistry(self.models_dir, allow_synthetic=settings.allow_synthetic_models)
        # {model_id: ((model_card.json mtime_ns, checkpoint.json mtime_ns), card summary)}: analysis_status is
        # polled every second, so the card is re-read only when one of its two files changes (D-33).
        self._card_cache: dict[str, tuple[tuple[int | None, int | None], dict[str, Any]]] = {}
        # {model_id: (checkpoint.json mtime_ns, contract details)}: same polling discipline for the
        # display-label fields (20E-01), which also read the checkpoint contract.
        self._contract_cache: dict[str, tuple[int | None, dict[str, Any]]] = {}
        # {inference_id: slide_id} filled after a successful lookup by require_fresh_inference (D-08); every hit
        # is re-validated by reading the result again, so a removed result falls back to the directory scan.
        self._inference_slide_cache: dict[str, str] = {}

    # ------------------------------------------------------------------ catalogues
    def list_encoders(self) -> list[EncoderInfo]:
        infos = []
        for spec in ENCODER_SPECS.values():
            avail = encoder_availability(spec, self.encoder_weights_dir)
            infos.append(EncoderInfo(
                encoder_id=spec.encoder_id,
                encoder_version=spec.encoder_version,
                display_name=spec.display_name,
                category=spec.category,
                pretraining_domain=spec.pretraining_domain,
                embedding_dim=spec.embedding_dim,
                license=spec.license,
                source=spec.source,
                available=avail["available"],
                unavailable_reason=avail["reason"],
                library=spec.library,
                license_id=spec.license_id,
                license_url=spec.license_url,
                license_requires_acceptance=spec.license_requires_acceptance,
                license_accepted=avail.get("license_accepted"),
                weights_size_bytes=spec.weights_size_bytes,
            ))
        return infos

    def list_models(self) -> list[ModelInfo]:
        out = []
        entries = self.model_registry.list_models()
        cards = {e.model_id: self._card_summary(e.model_id) for e in entries if e.status == "available"}
        deployed_id = _newest_deployed_claim(entries, cards)
        for entry in entries:
            s = entry.summary or {}
            card = {**cards.get(entry.model_id, {}), "deployed": entry.model_id == deployed_id}
            out.append(ModelInfo(
                model_id=entry.model_id,
                status=entry.status,
                reason=entry.reason,
                model_version=s.get("model_version"),
                architecture=s.get("architecture"),
                task_id=s.get("task_id"),
                task_name=s.get("task_name"),
                class_names=s.get("class_names", []),
                encoder_id=s.get("encoder_id"),
                encoder_ids=list(s.get("encoder_ids") or ([s["encoder_id"]] if s.get("encoder_id") else [])),
                fusion=s.get("fusion"),
                patch_extraction=s.get("patch_extraction"),
                provenance=s.get("provenance"),
                created_at=s.get("created_at"),
                **card,
                **self._display_fields(entry, card),
            ))
        return out

    def _card_summary(self, model_id: str) -> dict[str, Any]:
        """Public card fields of one available model, or ``{}`` (all null) when it has no valid current card.

        Only named fields are copied; neither the raw card nor the checkpoint summary reaches the response.
        """
        try:
            directory = self.model_registry.resolve_dir(model_id)
        except CheckpointError:
            return {}
        key = (_mtime_ns(directory / MODEL_CARD_FILE), _mtime_ns(directory / CHECKPOINT_JSON))
        cached = self._card_cache.get(model_id)
        if cached is not None and cached[0] == key:
            return cached[1]
        summary = _card_public_fields(load_model_card(directory)) if key[0] is not None else {}
        self._card_cache[model_id] = (key, summary)
        return summary

    def _contract_details(self, model_id: str) -> dict[str, Any]:
        """Named contract fields the display labels need (architecture, model_config, training, encoders).

        ``{}`` when the checkpoint cannot be read (the labels then fall back to the card and the model id).
        """
        try:
            directory = self.model_registry.resolve_dir(model_id)
        except CheckpointError:
            return {}
        key = _mtime_ns(directory / CHECKPOINT_JSON)
        cached = self._contract_cache.get(model_id)
        if cached is not None and cached[0] == key:
            return cached[1]
        try:
            contract = read_contract(directory)
        except CheckpointError:
            details: dict[str, Any] = {}
        else:
            details = {
                "architecture": contract.architecture,
                "model_config": dict(contract.model_config or {}),
                "training": dict(contract.training or {}),
                "encoders": [
                    {"encoder_id": entry.get("encoder_id")} for entry in (contract.encoders or [])
                ],
            }
        self._contract_cache[model_id] = (key, details)
        return details

    def _display_fields(self, entry: Any, card: dict[str, Any] | None) -> dict[str, Any]:
        """Readable model names (20E-01 U1): variant_id, mixer, role and display_label.

        Every value is derived from the validated card or the checkpoint contract, never from a
        hard-coded id table: the variant is the card's ``deployment.variant_id``, else ``model.variant``,
        else the refit ``epochs_source`` variant recorded by the card protocol or the checkpoint training
        section (M1); the mixer is the contract ``model_config.mixer`` of a ``context_mil`` checkpoint;
        encoder names are the encoder specs' display names cut at ``" ("``. Without a usable contract
        (an invalid entry) every field is ``None`` and the frontend falls back to the model id; a valid
        checkpoint without a card still names its encoders but carries no variant, mixer or role. ``role`` is
        ``experimental`` for an experimental card, ``deployed`` for the deployed claim, ``baseline`` for
        the ``release_v1.yaml`` baseline id, else ``None``.
        """
        blank = {"display_label": None, "variant_id": None, "mixer": None, "role": None}
        if entry.status != "available":
            return dict(blank)
        card = card or {}

        def section(value: Any) -> dict[str, Any]:
            return value if isinstance(value, dict) else {}

        contract = self._contract_details(entry.model_id)
        variant = (
            section(card.get("deployment")).get("variant_id")
            or card.get("variant")  # _card_public_fields projects card model.variant as "variant"
            or section(section(section(card.get("protocol")).get("refit")).get("epochs_source")).get("variant")
            or section(section(section(contract.get("training")).get("refit")).get("epochs_source")).get("variant")
        )
        variant_id = variant if isinstance(variant, str) and variant else None
        mixer_raw = section(contract.get("model_config")).get("mixer")
        mixer = (
            mixer_raw
            if contract.get("architecture") == "context_mil" and isinstance(mixer_raw, str) and mixer_raw
            else None
        )
        parts = [entry.get("encoder_id") for entry in (contract.get("encoders") or [])]
        if not parts:
            summary = entry.summary or {}
            parts = list(summary.get("encoder_ids") or ([summary["encoder_id"]] if summary.get("encoder_id") else []))
        names = [_short_encoder_name(str(part)) for part in parts if part]
        if mixer is not None:
            names.append(mixer[:1].upper() + mixer[1:])
        short = variant_id or entry.model_id
        if card.get("experimental") is True:
            role: str | None = "experimental"
        elif card.get("deployed") is True:
            role = "deployed"
        elif entry.model_id == _baseline_model_id():
            role = "baseline"
        else:
            role = None
        label = f"{short} · {' + '.join(names)}" if names else short
        if role is not None:
            label = f"{label} ({role})"
        return {"display_label": label, "variant_id": variant_id, "mixer": mixer, "role": role}

    # ------------------------------------------------------------------ library states (Phase 22)
    def with_analysis_states(self, summaries: list[SlideSummary]) -> list[SlideSummary]:
        """``summaries`` with ``analysis_state`` and ``result_model_id``; one bad slide never breaks the list."""
        if not summaries:
            return summaries
        active = {j.slide_id for j in self.jobs.store.active_jobs((JOB_FEATURE_EXTRACTION, JOB_INFERENCE))}
        models = {m.model_id: m.deployed for m in self.list_models() if m.status == "available"}
        out = []
        for summary in summaries:
            try:
                update = self._analysis_state(summary.slide_id, active, models)
            except Exception as exc:  # the type only: a message could carry a file name
                logger.warning("No analysis state for slide %s (%s).", summary.slide_id, type(exc).__name__)
                update = {}
            out.append(summary.model_copy(update=update))
        return out

    def _analysis_state(self, slide_id: str, active: set[str], models: dict[str, bool]) -> dict[str, Any]:
        """A result counts only if it is for the current slide file, from an available model, and not a hidden
        synthetic fixture (the same rules as :meth:`require_fresh_inference`)."""
        current = str(self.registry.file_version(self.registry.resolve(slide_id).abs_path))
        with_result = [
            r["model_id"]
            for r in list_inference_results(self.processed_dir, slide_id)  # newest first
            if r.get("slide_version") == current
            and r.get("model_id") in models
            and (r.get("model_provenance") != PROVENANCE_SYNTHETIC or self.settings.allow_synthetic_models)
        ]
        model_id = next((m for m in with_result if models[m]), with_result[0] if with_result else None)
        state = "running" if slide_id in active else "ready" if model_id else "not_analysed"
        return {"analysis_state": state, "result_model_id": model_id}

    # ------------------------------------------------------------------ Phase 2 data
    def list_patch_extractions(self, slide_id: str) -> list[PatchExtractionSummary]:
        record = self.registry.resolve(slide_id)
        current = str(self.registry.file_version(record.abs_path))
        out = []
        for meta in list_patch_manifests(self.processed_dir, slide_id):
            count = int(meta.get("patch_count", 0))
            if meta.get("slide_version") != current:
                status = PatchDataStatus.STALE
            elif count == 0:
                status = PatchDataStatus.EMPTY
            else:
                status = PatchDataStatus.READY
            out.append(PatchExtractionSummary(
                extraction_id=meta["extraction_id"],
                status=status,
                patch_count=count,
                extraction_config=meta.get("extraction_config", {}),
                native_level=int(meta.get("native_level", 0)),
                native_level_downsample=float(meta.get("native_level_downsample", 1.0)),
                footprint=meta.get("footprint"),
                roi=meta.get("roi"),
                tissue_mask_id=meta.get("tissue_mask_id"),
                resolution=meta.get("resolution"),
                created_at=meta.get("created_at"),
            ))
        return out

    def _ready_manifest(self, slide_id: str, extraction_id: str) -> tuple[SlideRecord, str, PatchManifest]:
        record = self.registry.resolve(slide_id)
        if not EXTRACTION_ID_PATTERN.match(extraction_id):
            raise PatchManifestNotFoundError(f"Invalid extraction id '{extraction_id}'.")
        directory = self.processed_dir / slide_id / extraction_id
        if not directory.is_dir():
            raise PatchManifestNotFoundError(
                f"No saved patch manifest '{extraction_id}' for this slide. Run Phase 2 'Extract & Save' first."
            )
        try:
            manifest = load_patch_manifest(directory)
        except PatchManifestError as exc:
            raise InvalidPatchManifestError(str(exc)) from exc
        if manifest.slide_id != slide_id:
            raise InvalidPatchManifestError("Patch manifest belongs to a different slide.")
        current = str(self.registry.file_version(record.abs_path))
        if manifest.slide_version != current:
            raise StalePatchManifestError(
                "The slide file changed after this patch manifest was created; re-run Phase 2 extraction."
            )
        if manifest.patch_count == 0:
            raise EmptyPatchManifestError("The patch manifest contains no patches.")
        return record, current, manifest

    # ------------------------------------------------------------------ features
    def _encoder(self, encoder_id: str) -> tuple[EncoderSpec, str]:
        try:
            spec = get_encoder_spec(encoder_id)
        except AiUnknownEncoderError as exc:
            raise UnknownEncoderError(str(exc)) from exc
        avail = encoder_availability(spec, self.encoder_weights_dir)
        if not avail["available"]:
            reason = avail["reason"] or "Encoder weights are not available."
            # Name the failing encoder even when the reason text does not (e.g. a checksum failure).
            if spec.encoder_id not in reason:
                reason = f"Encoder '{spec.encoder_id}': {reason}"
            raise EncoderUnavailableError(reason)
        return spec, avail["weights_sha256"]

    @staticmethod
    def _identity(manifest: PatchManifest, spec: EncoderSpec, weights_sha256: str) -> FeatureCacheIdentity:
        return FeatureCacheIdentity.build(
            manifest,
            encoder_id=spec.encoder_id,
            encoder_version=spec.encoder_version,
            encoder_weights_sha256=weights_sha256,
            preprocessing_fingerprint=spec.preprocessing.fingerprint(),
        )

    def _extraction_settings(self, overrides: ExtractionOverrides) -> dict[str, Any]:
        s = self.settings
        return {
            "batch_size": overrides.batch_size or s.ai_batch_size,
            "num_workers": s.ai_num_workers if overrides.num_workers is None else overrides.num_workers,
            "device": overrides.device or s.ai_device,
            "precision": overrides.precision or s.ai_precision,
        }

    def list_features(self, slide_id: str) -> list[FeatureCacheInfo]:
        self.registry.resolve(slide_id)
        return [_feature_info(m) for m in list_feature_caches(self.processed_dir, slide_id)]

    def submit_feature_extraction(self, slide_id: str, req: FeatureExtractionRequest) -> FeatureStatusResponse:
        record, version, manifest = self._ready_manifest(slide_id, req.extraction_id)
        ids = list(req.encoder_ids) if req.encoder_ids else [req.encoder_id]

        # Validate every id in request order before building any path or job: the first failure names its id (D-29).
        specs_and_shas = [self._encoder(encoder_id) for encoder_id in ids]
        parts = []  # (spec, feature_id, cache entry or None), request order
        for spec, weights_sha in specs_and_shas:
            identity = self._identity(manifest, spec, weights_sha)
            entry = find_feature_cache(
                self.processed_dir, identity, expected_patch_count=manifest.patch_count, expected_dim=spec.embedding_dim
            )
            parts.append((spec, identity.feature_id(), entry))

        encoder_ids = [spec.encoder_id for spec, _, _ in parts]
        feature_ids = [fid for _, fid, _ in parts]
        caches = [_feature_info(entry.manifest) for _, _, entry in parts if entry is not None]
        first_entry = parts[0][2]
        base = dict(
            feature_id=feature_ids[0], slide_id=slide_id, extraction_id=manifest.extraction_id,
            encoder_id=encoder_ids[0], feature_ids=feature_ids, encoder_ids=encoder_ids, caches=caches,
        )
        first_cache = _feature_info(first_entry.manifest) if first_entry is not None else None

        missing = [(spec.encoder_id, fid) for spec, fid, entry in parts if entry is None]
        if not missing:
            return FeatureStatusResponse(**base, status=ProcessingStatus.COMPLETED, cache=first_cache)

        missing_encoder_ids = [e for e, _ in missing]
        missing_feature_ids = [f for _, f in missing]
        job, _ = self.jobs.submit(JOB_FEATURE_EXTRACTION, slide_id, feature_job_key(missing_feature_ids), {
            "slide_id": slide_id,
            "slide_path": str(record.abs_path),
            "expected_slide_version": version,
            "extraction_dir": str(manifest.directory),
            "encoder_id": missing_encoder_ids[0],
            "encoder_ids": missing_encoder_ids,
            "feature_ids": missing_feature_ids,
            "encoder_weights_dir": str(self.encoder_weights_dir),
            "processed_dir": str(self.processed_dir),
            "extraction": self._extraction_settings(req),
            "ollama_host": self.settings.ollama_host,
            "gpu_lease_wait_s": self.settings.gpu_lease_wait_s,
        })
        return FeatureStatusResponse(**base, status=ProcessingStatus(job.status), cache=first_cache, job=_job_info(job))

    def get_feature(self, slide_id: str, feature_id: str) -> FeatureStatusResponse:
        self.registry.resolve(slide_id)
        if not FEATURE_ID_PATTERN.match(feature_id):
            raise FeatureNotFoundError(f"Invalid feature id '{feature_id}'.")
        for meta in list_feature_caches(self.processed_dir, slide_id):
            if meta["feature_id"] == feature_id:
                ident = meta["identity"]
                cache = _feature_info(meta)
                return FeatureStatusResponse(
                    feature_id=feature_id, slide_id=slide_id, extraction_id=ident["extraction_id"],
                    encoder_id=ident["encoder_id"], status=ProcessingStatus.COMPLETED, cache=cache,
                    feature_ids=[feature_id], encoder_ids=[ident["encoder_id"]], caches=[cache],
                )
        # A composite job is stored under the '+'-joined key of its missing parts (D-30/D-32).
        job = self.jobs.latest_for_feature(feature_id)
        if job is None or job.slide_id != slide_id:
            raise FeatureNotFoundError(f"Feature cache '{feature_id}' not found for this slide.")
        encoder_id = _job_encoder_id(job.spec, feature_id)
        return FeatureStatusResponse(
            feature_id=feature_id, slide_id=slide_id,
            extraction_id=Path(job.spec["extraction_dir"]).name, encoder_id=encoder_id,
            status=ProcessingStatus(job.status), job=_job_info(job),
            feature_ids=[feature_id], encoder_ids=[encoder_id],
        )

    # ------------------------------------------------------------------ prediction
    def submit_prediction(self, slide_id: str, req: PredictionRequest) -> InferenceStatusResponse:
        record, version, manifest = self._ready_manifest(slide_id, req.extraction_id)
        try:
            contract = self.model_registry.load_contract(req.model_id)
        except ModelNotFoundError as exc:
            raise ModelUnavailableError(str(exc)) from exc
        except CheckpointError as exc:
            raise ModelUnavailableError(f"Model '{req.model_id}' has an invalid checkpoint: {exc}") from exc

        problems = check_patch_compatibility(contract, manifest.extraction_config)
        if problems:
            raise IncompatibleModelError(
                f"Model '{contract.model_id}' was trained on differently defined patches: " + "; ".join(problems)
            )

        # D-23: the bag is every part of ``contract.encoders`` in contract order (a 1.0 contract is one part).
        # Each part is checked like the single-encoder case and gets its own feature id; the inference id is
        # computed from the composite key exactly as the pipeline does, so one id names one result.
        parts = list(contract.encoders or [])
        multi = len(parts) >= 2
        feature_ids: list[str] = []
        for k, part in enumerate(parts):
            prefix = f"part {k} ({part.get('role')}): " if multi else ""
            try:
                spec, weights_sha = self._encoder(part["encoder_id"])
            except EncoderUnavailableError as exc:
                if not multi:
                    raise
                raise EncoderUnavailableError(prefix + str(exc)) from exc
            if weights_sha != part.get("encoder_weights_sha256"):
                raise IncompatibleModelError(
                    prefix + "Installed encoder weights differ from the weights the model was trained with."
                )
            if spec.preprocessing.fingerprint() != part.get("preprocessing_fingerprint"):
                raise IncompatibleModelError(
                    prefix + "Encoder preprocessing differs from the preprocessing the model was trained with."
                )
            feature_ids.append(self._identity(manifest, spec, weights_sha).feature_id())
        try:
            bag_key = bag_feature_key(feature_ids)
        except ValueError as exc:
            raise IncompatibleModelError(f"Model '{contract.model_id}' has an invalid encoder list: {exc}") from exc
        inference_id = compute_inference_id(bag_key, contract.model_id, contract.weights_sha256 or "")
        base = dict(
            inference_id=inference_id, slide_id=slide_id, model_id=contract.model_id,
            feature_id=feature_ids[0], feature_ids=feature_ids,
        )

        existing = load_inference_result(self.processed_dir, slide_id, inference_id)
        if existing is not None:
            return InferenceStatusResponse(
                **{**base, "feature_ids": _result_feature_ids(existing) or feature_ids},
                status=ProcessingStatus.COMPLETED, result=InferenceResult(**_result_fields(existing)),
            )

        job, _ = self.jobs.submit(JOB_INFERENCE, slide_id, inference_id, {
            "slide_id": slide_id,
            "slide_path": str(record.abs_path),
            "expected_slide_version": version,
            "extraction_dir": str(manifest.directory),
            "model_id": contract.model_id,
            "models_dir": str(self.models_dir),
            "encoder_weights_dir": str(self.encoder_weights_dir),
            "processed_dir": str(self.processed_dir),
            "extraction": self._extraction_settings(req),
            "allow_synthetic_models": self.settings.allow_synthetic_models,
            "ollama_host": self.settings.ollama_host,
            "gpu_lease_wait_s": self.settings.gpu_lease_wait_s,
            "feature_id": feature_ids[0],
            "feature_ids": feature_ids,
        })
        return InferenceStatusResponse(**base, status=ProcessingStatus(job.status), job=_job_info(job))

    def analyze(
        self,
        slide_id: str,
        model_id: str | None,
        *,
        manager: SlideManager,
        tissue_service: TissueService,
        patch_service: PatchService,
    ) -> InferenceStatusResponse:
        """One-click analysis: patches of the whole tissue (reused when saved), then one prediction job.

        The ``inference`` job extracts whatever features are missing and predicts in the same worker process, so it is
        the whole remaining work. Its dedup key makes a second click return the running job.
        """
        self.registry.resolve(slide_id)
        if model_id is None:
            model_id = next((m.model_id for m in self.list_models() if m.status == "available" and m.deployed), None)
            if model_id is None:
                raise ModelUnavailableError(MODEL_UNAVAILABLE_MESSAGE)
        try:  # before any slide work, so a wrong model fails at once
            contract = self.model_registry.load_contract(model_id)
        except (ModelNotFoundError, CheckpointError) as exc:
            raise ModelUnavailableError(str(exc)) from exc
        for part in contract.encoders or []:
            self._encoder(part["encoder_id"])

        extraction_id = next(
            (
                e.extraction_id
                for e in self.list_patch_extractions(slide_id)
                if e.status == PatchDataStatus.READY
                and e.roi is None
                and e.tissue_mask_id is not None
                and not check_patch_compatibility(contract, e.extraction_config)
            ),
            None,
        )
        if extraction_id is None:
            mask = tissue_service.generate_mask(manager, slide_id, TissueDetectionParams())
            has_mpp = self._has_mpp(manager, slide_id)
            grid = patch_service.generate_grid_preview(
                manager, tissue_service, slide_id, ANALYZE_PATCHES_MPP if has_mpp else ANALYZE_PATCHES_NATIVE,
                None, mask.mask_id,
            )
            if grid.accepted_count == 0:
                raise EmptyPatchManifestError("No tissue was found on this slide, so there is nothing to analyse.")
            patch_service.persist_extraction(manager, slide_id, grid.extraction_id, mask.mask_id)
            extraction_id = grid.extraction_id
        return self.submit_prediction(slide_id, PredictionRequest(extraction_id=extraction_id, model_id=model_id))

    @staticmethod
    def _has_mpp(manager: SlideManager, slide_id: str) -> bool:
        metadata = manager.get_metadata(slide_id)
        return metadata.mpp_x is not None and metadata.mpp_y is not None

    def get_inference(self, inference_id: str) -> InferenceStatusResponse:
        if not INFERENCE_ID_PATTERN.match(inference_id):
            raise InferenceNotFoundError(f"Invalid inference id '{inference_id}'.")
        job = self.jobs.latest(inference_id)
        slide_ids = [job.slide_id] if job is not None else self._slide_dirs()
        for sid in slide_ids:
            result = load_inference_result(self.processed_dir, sid, inference_id)
            if result is not None:
                return InferenceStatusResponse(
                    inference_id=inference_id, slide_id=sid, model_id=result["model_id"],
                    feature_id=result["feature_cache_id"], feature_ids=_result_feature_ids(result),
                    status=ProcessingStatus.COMPLETED, result=InferenceResult(**_result_fields(result)),
                    job=_job_info(job) if job is not None else None,
                )
        if job is None:
            raise InferenceNotFoundError(f"Inference '{inference_id}' not found.")
        feature_id = job.spec.get("feature_id", "")
        listed = job.spec.get("feature_ids")
        pending_ids = [str(f) for f in listed] if isinstance(listed, list) and listed else ([feature_id] if feature_id else [])
        return InferenceStatusResponse(
            inference_id=inference_id, slide_id=job.slide_id, model_id=job.spec["model_id"],
            feature_id=feature_id, feature_ids=pending_ids, status=ProcessingStatus(job.status), job=_job_info(job),
        )

    def require_fresh_inference(self, inference_id: str) -> FreshInference:
        """The single freshness decision for every explainability and screening route (D-08).

        Steps, in this order: (1) id pattern, else 404 ``inference_not_found``; (2) the owning slide, from the
        in-memory cache, ``jobs.latest`` or a scan of the processed directory; (3) ``load_inference_result``, else
        404; (4) a synthetic-fixture result is hidden (404 ``model_unavailable``) unless ``allow_synthetic_models``,
        before any staleness answer so its existence is never revealed; (5) ``registry.resolve``, else 404
        ``slide_not_found``; (6) the slide file version differs from the one the result was computed on: 409
        ``stale_inference``; (7) the stored ``extraction_id`` matches ``EXTRACTION_ID_PATTERN`` before it is used
        to build ``manifest_dir``. No pipeline-version check here (callers apply R-47 after this). Exception texts
        carry ids only, never paths.
        """
        if not isinstance(inference_id, str) or not INFERENCE_ID_PATTERN.fullmatch(inference_id):
            raise InferenceNotFoundError("Invalid inference id.")
        slide_id, result = self._locate_inference(inference_id)
        if result is None or slide_id is None:
            raise InferenceNotFoundError(f"Inference '{inference_id}' not found.")
        if result.get("model_provenance") == PROVENANCE_SYNTHETIC and not self.settings.allow_synthetic_models:
            raise ModelUnavailableError(MODEL_UNAVAILABLE_MESSAGE)
        record = self.registry.resolve(slide_id)
        try:
            current = str(self.registry.file_version(record.abs_path))
        except OSError as exc:
            raise SlideNotFoundError(f"Slide '{slide_id}' no longer exists on disk.") from exc
        if current != result.get("slide_version"):
            raise StaleInferenceError(
                f"The slide file changed after inference '{inference_id}' was computed; run the analysis again."
            )
        extraction_id = result.get("extraction_id")
        if not isinstance(extraction_id, str) or not EXTRACTION_ID_PATTERN.fullmatch(extraction_id):
            raise InferenceNotFoundError(f"Inference '{inference_id}' not found.")
        self._inference_slide_cache[inference_id] = slide_id
        return FreshInference(
            slide_id=slide_id,
            record=record,
            result=result,
            inference_dir=inference_dir(self.processed_dir, slide_id, inference_id),
            manifest_dir=self.processed_dir / slide_id / extraction_id,
        )

    def _locate_inference(self, inference_id: str) -> tuple[str | None, dict[str, Any] | None]:
        """Owning slide id and stored result of ``inference_id``: cache, then ``jobs.latest``, then a dir scan."""
        candidates: list[str] = []
        cached = self._inference_slide_cache.get(inference_id)
        if cached is not None:
            candidates.append(cached)
        job = self.jobs.latest(inference_id)
        if job is not None and job.slide_id not in candidates:
            candidates.append(job.slide_id)
        for slide_id in candidates:
            result = self._load_result(slide_id, inference_id)
            if result is not None:
                return slide_id, result
        self._inference_slide_cache.pop(inference_id, None)
        for slide_id in self._slide_dirs():
            if slide_id in candidates:
                continue
            result = self._load_result(slide_id, inference_id)
            if result is not None:
                return slide_id, result
        return None, None

    def _load_result(self, slide_id: str, inference_id: str) -> dict[str, Any] | None:
        if not _SLIDE_DIR_PATTERN.match(slide_id):
            return None
        result = load_inference_result(self.processed_dir, slide_id, inference_id)
        return result if isinstance(result, dict) else None

    def _slide_dirs(self) -> list[str]:
        if not self.processed_dir.is_dir():
            return []
        return [p.name for p in self.processed_dir.iterdir() if p.is_dir() and _SLIDE_DIR_PATTERN.match(p.name)]

    # ------------------------------------------------------------------ jobs / aggregate
    def get_job(self, job_id: str) -> JobInfo:
        job = self.jobs.get(job_id) if JOB_ID_PATTERN.match(job_id) else None
        if job is None:
            raise JobNotFoundError(f"Job '{job_id}' not found.")
        return _job_info(job)

    def cancel_job(self, job_id: str) -> JobInfo:
        job = self.jobs.get(job_id) if JOB_ID_PATTERN.match(job_id) else None
        if job is None:
            raise JobNotFoundError(f"Job '{job_id}' not found.")
        if job.job_type not in (JOB_FEATURE_EXTRACTION, JOB_INFERENCE):
            raise JobNotCancellableError("Only feature extraction and prediction jobs can be cancelled.")
        return _job_info(self.jobs.cancel(job_id) or job)

    def analysis_status(self, slide_id: str) -> AnalysisStatusResponse:
        extractions = self.list_patch_extractions(slide_id)  # validates slide_id
        jobs = self.jobs.list_jobs(slide_id, limit=20)
        return AnalysisStatusResponse(
            slide_id=slide_id,
            patch_extractions=extractions,
            feature_caches=[_feature_info(m) for m in list_feature_caches(self.processed_dir, slide_id)],
            encoders=self.list_encoders(),
            models=self.list_models(),
            active_jobs=[_job_info(j) for j in jobs if j.is_active],
            recent_jobs=[_job_info(j) for j in jobs[:10]],
            inference_results=[
                InferenceResult(**_result_fields(r)) for r in list_inference_results(self.processed_dir, slide_id)[:10]
            ],
            model_unavailable_message=MODEL_UNAVAILABLE_MESSAGE,
        )


# --------------------------------------------------------------------------- #
# Conversions
# --------------------------------------------------------------------------- #
def _job_info(job: JobRecord) -> JobInfo:
    from wsi_ai.workers.job_kinds import lane_of

    return JobInfo(**{**job.public_dict(), "lane": lane_of(job.job_type)})


def _job_encoder_id(spec: dict[str, Any], feature_id: str) -> str:
    """Encoder id of ``feature_id`` inside a feature job spec (D-32): the aligned list index, else the legacy key."""
    encoder_ids, feature_ids = spec.get("encoder_ids"), spec.get("feature_ids")
    if isinstance(encoder_ids, list) and isinstance(feature_ids, list) and feature_id in feature_ids:
        index = feature_ids.index(feature_id)
        if index < len(encoder_ids):
            return encoder_ids[index]
    return spec["encoder_id"]


def _result_feature_ids(result: dict[str, Any]) -> list[str]:
    """Feature ids of a stored result in contract order: the 1.1 list, else the 1.0 single id (D-23)."""
    listed = result.get("feature_cache_ids")
    if isinstance(listed, list) and listed:
        return [str(f) for f in listed]
    single = result.get("feature_cache_id")
    return [single] if single else []


def _feature_info(meta: dict[str, Any]) -> FeatureCacheInfo:
    ident = meta["identity"]
    return FeatureCacheInfo(
        feature_id=meta["feature_id"],
        extraction_id=ident["extraction_id"],
        patch_count=int(meta["patch_count"]),
        embedding_dim=int(meta["embedding_dim"]),
        encoder_id=ident["encoder_id"],
        encoder_version=ident["encoder_version"],
        encoder_category=(meta.get("encoder") or {}).get("category"),
        runtime=meta.get("runtime"),
        created_at=meta.get("created_at"),
    )


def _mtime_ns(path: Path) -> int | None:
    try:
        return path.stat().st_mtime_ns
    except OSError:
        return None


def _short_encoder_name(encoder_id: str) -> str:
    """The encoder spec's display name cut at ``" ("`` (``ResNet-50``, ``Swin-T``); the id when unknown."""
    spec = ENCODER_SPECS.get(encoder_id)
    if spec is None:
        return encoder_id
    return spec.display_name.split(" (", 1)[0]


_BASELINE_CACHE: dict[str, tuple[int | None, str | None]] = {}


def _baseline_model_id() -> str | None:
    """The ``release_v1.yaml`` baseline id (read-only use of the frozen file); ``None`` when unreadable."""
    from wsi_ai.runtime.paths import experiments_configs_dir

    path = experiments_configs_dir() / "release_v1.yaml"
    key = str(path)
    try:
        mtime: int | None = path.stat().st_mtime_ns
    except OSError:
        mtime = None
    cached = _BASELINE_CACHE.get(key)
    if cached is not None and cached[0] == mtime:
        return cached[1]
    value: str | None = None
    if mtime is not None:
        try:
            import yaml

            data = yaml.safe_load(path.read_text(encoding="utf-8"))
            raw = data.get("baseline_model_id") if isinstance(data, dict) else None
            value = raw if isinstance(raw, str) and raw else None
        except Exception:  # noqa: BLE001 - a broken release file must never break the model list
            value = None
    _BASELINE_CACHE[key] = (mtime, value)
    return value


def _newest_deployed_claim(entries: list[Any], cards: dict[str, dict[str, Any]]) -> str | None:
    """The one model id allowed to read ``deployed`` (D-23): among available models whose validated card claims
    ``deployment.status == "deployed"``, the newest ``created_at`` (ties: the greater model id, so the answer is
    stable). ``None`` when no valid card claims it."""
    claims = [
        ((e.summary or {}).get("created_at") or "", e.model_id)
        for e in entries
        if e.status == "available" and cards.get(e.model_id, {}).get("deployed")
    ]
    return max(claims)[1] if claims else None


def _int_or_none(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _finite_or_none(value: Any) -> float | None:
    ok = isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
    return float(value) if ok else None


def _held_out_public_fields(block: dict[str, Any]) -> dict[str, Any]:
    """The Phase 16 ``ModelInfo`` fields of a card's top-level ``held_out_test`` block (D-35, UI-SPEC O1).

    Explicit ``.get()`` projection of named fields only (the block is never copied). ``held_out_roc_auc`` exists only
    for an ``evaluated`` block; a value or interval that is not finite numbers becomes ``None`` (the panel then shows
    n/a, never a guess). The two counts are read whenever the block carries an integer.
    """
    roc: dict[str, Any] | None = None
    if block.get("status") == "evaluated":
        metrics = block.get("metrics")
        entry = metrics.get("roc_auc") if isinstance(metrics, dict) else None
        entry = entry if isinstance(entry, dict) else {}
        raw_ci = entry.get("ci95")
        ci = [_finite_or_none(v) for v in raw_ci] if isinstance(raw_ci, list) and len(raw_ci) == 2 else None
        label = block.get("label")
        roc = {
            "value": _finite_or_none(entry.get("value")),
            "ci95": ci if ci is not None and None not in ci else None,
            "n_patients": _int_or_none(block.get("n_patients")),
            "n_institutions": _int_or_none(block.get("n_institutions")),
            "label": label if isinstance(label, str) else None,
        }
    return {
        "held_out_roc_auc": roc,
        "held_out_test_access_count": _int_or_none(block.get("test_access_count")),
        "held_out_rerun_count": _int_or_none(block.get("rerun_count")),
    }


def _inference_override_note(card: dict[str, Any]) -> str | None:
    """The recorded inference override of an experimental card, plus its parity note (D2 option (a)).

    Both halves come from the validated card only: ``{path} -> {value}`` sorted by path, then the card's
    own ``parity_note``. ``None`` when the card records no overrides. The demo shows this string next to
    the "reference (recorded override)" scan backend.
    """
    overrides = card.get("inference_overrides")
    if not isinstance(overrides, dict) or not overrides:
        return None
    note = "Recorded inference override: " + ", ".join(
        f"{path} -> {overrides[path]}" for path in sorted(overrides)
    ) + "."
    parity = card.get("parity_note")
    if isinstance(parity, str) and parity.strip():
        note += f" {parity.strip()}"
    return note


def _card_public_fields(card: dict[str, Any] | None) -> dict[str, Any]:
    """ModelInfo card fields from a validated model card (``None`` card -> no fields)."""
    if card is None:
        return {}

    def section(name: str) -> dict[str, Any]:
        value = card.get(name)
        return value if isinstance(value, dict) else {}

    cv = section("cv_estimate")
    scope = section("task").get("scope_statement")
    return {
        # The fixed-split model (P1) has no V-variant in ``model``; its name is in the deployment block.
        "variant": section("model").get("variant") or section("deployment").get("variant_id"),
        "honesty_level": card.get("honesty_level"),
        "held_out_test_status": section("held_out_test").get("status"),
        **_held_out_public_fields(section("held_out_test")),
        "cv_estimate": {k: cv.get(k) for k in ("metric", "mean", "ci95", "label")} if cv else None,
        "calibration_method": section("calibration").get("method"),
        "scope_statement": scope.get("en") if isinstance(scope, dict) else None,
        # A claim only: list_models lets a single model keep it. Read from the validated card, never free text.
        "deployed": section("deployment").get("status") == model_card.DEPLOYMENT_DEPLOYED,
        # Experimental models are shown next to the deployed one; the deployed claim ignores them by construction.
        "experimental": section("deployment").get("status") == model_card.DEPLOYMENT_EXPERIMENTAL,
        "inference_override_note": _inference_override_note(card),
        "refit_note": model_card.card_refit_note(card),
        "calibration_note": model_card.card_calibration_note(card),
    }


def _display_percents(probs: Any) -> dict[str, str] | None:
    """D-37 display strings for a class -> probability map; ``None`` when the map is not a mapping or any
    value is missing, non-finite, out of [0, 1] or not a real number (the panel then shows n/a, never a guess)."""
    if not isinstance(probs, dict):
        return None
    try:
        return {str(name): format_confidence_percent(value, "en") for name, value in probs.items()}
    except (ValueError, TypeError):
        return None


def _result_fields(result: dict[str, Any]) -> dict[str, Any]:
    fields = {k: v for k, v in result.items() if k in InferenceResult.model_fields}
    # Always derived from the stored numbers (stored and fresh results alike): any stored display text is ignored.
    fields["class_probabilities_display"] = _display_percents(fields.get("class_probabilities"))
    fields["calibrated_class_probabilities_display"] = _display_percents(fields.get("calibrated_class_probabilities"))
    return fields
