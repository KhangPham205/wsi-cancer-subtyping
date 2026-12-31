"""Phase 3 AI analysis endpoints: encoders, models, features, prediction, jobs.

POST endpoints only validate and enqueue work (202 Accepted) or return an
already-available result (200). Heavy processing runs in the background
worker process, so these handlers never block tile serving.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Response, status

from app.api.deps import get_analysis_service, get_manager, get_patch_service, get_tissue_service
from app.schemas.analysis import (
    AnalysisStatusResponse,
    AnalyzeRequest,
    EncoderInfo,
    FeatureCacheInfo,
    FeatureExtractionRequest,
    FeatureStatusResponse,
    InferenceStatusResponse,
    JobInfo,
    ModelInfo,
    PatchExtractionSummary,
    PredictionRequest,
    ProcessingStatus,
)
from app.services.analysis_service import AnalysisService
from app.services.patch_service import PatchService
from app.services.slide_manager import SlideManager
from app.services.tissue_service import TissueService

router = APIRouter(tags=["analysis"])


@router.get("/encoders", response_model=list[EncoderInfo])
def list_encoders(service: AnalysisService = Depends(get_analysis_service)) -> list[EncoderInfo]:
    return service.list_encoders()


@router.get("/models", response_model=list[ModelInfo])
def list_models(service: AnalysisService = Depends(get_analysis_service)) -> list[ModelInfo]:
    """Trained checkpoints in the trusted local registry (may be empty)."""
    return service.list_models()


@router.get("/slides/{slide_id}/analysis-status", response_model=AnalysisStatusResponse)
def analysis_status(slide_id: str, service: AnalysisService = Depends(get_analysis_service)) -> AnalysisStatusResponse:
    return service.analysis_status(slide_id)


@router.get("/slides/{slide_id}/patch-extractions", response_model=list[PatchExtractionSummary])
def list_patch_extractions(
    slide_id: str, service: AnalysisService = Depends(get_analysis_service)
) -> list[PatchExtractionSummary]:
    """Persisted Phase 2 patch manifests for the slide."""
    return service.list_patch_extractions(slide_id)


@router.get("/slides/{slide_id}/features", response_model=list[FeatureCacheInfo])
def list_features(slide_id: str, service: AnalysisService = Depends(get_analysis_service)) -> list[FeatureCacheInfo]:
    return service.list_features(slide_id)


@router.post("/slides/{slide_id}/features/extract", response_model=FeatureStatusResponse)
def extract_features(
    slide_id: str,
    request: FeatureExtractionRequest,
    response: Response,
    service: AnalysisService = Depends(get_analysis_service),
) -> FeatureStatusResponse:
    result = service.submit_feature_extraction(slide_id, request)
    if result.status != ProcessingStatus.COMPLETED:
        response.status_code = status.HTTP_202_ACCEPTED
    return result


@router.get("/slides/{slide_id}/features/{feature_id}", response_model=FeatureStatusResponse)
def get_feature(
    slide_id: str, feature_id: str, service: AnalysisService = Depends(get_analysis_service)
) -> FeatureStatusResponse:
    return service.get_feature(slide_id, feature_id)


@router.post("/slides/{slide_id}/predict", response_model=InferenceStatusResponse)
def predict(
    slide_id: str,
    request: PredictionRequest,
    response: Response,
    service: AnalysisService = Depends(get_analysis_service),
) -> InferenceStatusResponse:
    result = service.submit_prediction(slide_id, request)
    if result.status != ProcessingStatus.COMPLETED:
        response.status_code = status.HTTP_202_ACCEPTED
    return result


@router.post("/slides/{slide_id}/analyze", response_model=InferenceStatusResponse)
def analyze(
    slide_id: str,
    response: Response,
    request: AnalyzeRequest | None = None,
    service: AnalysisService = Depends(get_analysis_service),
    manager: SlideManager = Depends(get_manager),
    tissue_service: TissueService = Depends(get_tissue_service),
    patch_service: PatchService = Depends(get_patch_service),
) -> InferenceStatusResponse:
    """Everything from the slide file to a result: tissue and patches here, features and prediction in one job."""
    result = service.analyze(
        slide_id, request.model_id if request else None,
        manager=manager, tissue_service=tissue_service, patch_service=patch_service,
    )
    if result.status != ProcessingStatus.COMPLETED:
        response.status_code = status.HTTP_202_ACCEPTED
    return result


@router.get("/inference/{inference_id}", response_model=InferenceStatusResponse)
def get_inference(inference_id: str, service: AnalysisService = Depends(get_analysis_service)) -> InferenceStatusResponse:
    return service.get_inference(inference_id)


@router.get("/jobs/{job_id}", response_model=JobInfo)
def get_job(job_id: str, service: AnalysisService = Depends(get_analysis_service)) -> JobInfo:
    return service.get_job(job_id)


@router.post("/jobs/{job_id}/cancel", response_model=JobInfo)
def cancel_job(job_id: str, service: AnalysisService = Depends(get_analysis_service)) -> JobInfo:
    """Stop a feature-extraction or prediction job. A finished job is returned as it is."""
    return service.cancel_job(job_id)
