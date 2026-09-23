"""Phase 3 AI analysis endpoints: encoders, models, features, prediction, jobs.

POST endpoints only validate and enqueue work (202 Accepted) or return an
already-available result (200). Heavy processing runs in the background
worker process, so these handlers never block tile serving.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Response, status

from app.api.deps import get_analysis_service
from app.schemas.analysis import (
    AnalysisStatusResponse,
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


@router.get("/inference/{inference_id}", response_model=InferenceStatusResponse)
def get_inference(inference_id: str, service: AnalysisService = Depends(get_analysis_service)) -> InferenceStatusResponse:
    return service.get_inference(inference_id)


@router.get("/jobs/{job_id}", response_model=JobInfo)
def get_job(job_id: str, service: AnalysisService = Depends(get_analysis_service)) -> JobInfo:
    return service.get_job(job_id)
