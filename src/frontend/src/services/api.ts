// Same-origin /api requests. In dev, Vite proxies /api -> http://localhost:8000
// (see vite.config.ts). In preview/build, serve the backend behind the same origin
// or reverse-proxy /api to it. No hardcoded machine-specific URLs, no CDN.
const API_BASE = "/api";

export interface SlideSummary {
  slide_id: string;
  display_name: string;
  file_size_bytes: number;
  status: "ready" | "missing" | "unsupported" | "error";
}

export interface SlideMetadata {
  slide_id: string;
  display_name: string;
  width: number;
  height: number;
  level_count: number;
  level_dimensions: number[][];
  level_downsamples: number[];
  mpp_x: number | null;
  mpp_y: number | null;
  objective_power: number | null;
  vendor: string | null;
  file_size_bytes: number;
  dzi_url: string;
}

export interface HealthResponse {
  status: string;
  openslide_version: string | null;
  slides_count: number;
}

async function jsonOrThrow<T>(resp: Response): Promise<T> {
  if (!resp.ok) {
    let code = "http_error";
    let detail = `Request failed (${resp.status})`;
    try {
      const body = await resp.json();
      code = body?.error?.code ?? code;
      detail = body?.error?.detail ?? detail;
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(detail, code, resp.status);
  }
  return (await resp.json()) as T;
}

export class ApiError extends Error {
  constructor(
    message: string,
    readonly code: string,
    readonly status: number,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

export async function fetchHealth(): Promise<HealthResponse> {
  return jsonOrThrow(await fetch(`${API_BASE}/health`));
}

export async function fetchSlides(): Promise<SlideSummary[]> {
  return jsonOrThrow(await fetch(`${API_BASE}/slides`));
}

export async function fetchSlideMetadata(slideId: string): Promise<SlideMetadata> {
  return jsonOrThrow(await fetch(`${API_BASE}/slides/${encodeURIComponent(slideId)}`));
}

/** DZI URL for OpenSeadragon's tileSources. */
export function buildDziUrl(slideId: string): string {
  return `${API_BASE}/slides/${encodeURIComponent(slideId)}/slide.dzi`;
}

// ---- Phase 2: Tissue detection & patch extraction -------------------------

export interface TissueDetectionParams {
  thumbnail_max_dimension?: number;
  thresholding_method?: "fixed" | "otsu" | "adaptive";
  saturation_threshold?: number;
  value_threshold?: number;
  minimum_component_area?: number;
  minimum_hole_area?: number;
  morphology_kernel_size?: number;
}

export interface TissueMaskMetadata {
  mask_id: string;
  slide_id: string;
  slide_version: string;
  mask_width: number;
  mask_height: number;
  level0_width: number;
  level0_height: number;
  mask_to_level0_scale_x: number;
  mask_to_level0_scale_y: number;
  algorithm_name: string;
  algorithm_version: string;
  processing_parameters: TissueDetectionParams;
  created_at: string;
  tissue_fraction: number;
  overlay_url: string;
  cache_key: string;
}

export interface ROISpec {
  x: number;
  y: number;
  width: number;
  height: number;
}

export interface PatchExtractionParams {
  output_width?: number;
  output_height?: number;
  resolution_mode?: "target_mpp" | "native_level";
  target_mpp_x?: number | null;
  target_mpp_y?: number | null;
  native_level?: number | null;
  stride_x?: number | null;
  stride_y?: number | null;
  min_tissue_fraction?: number;
  boundary_policy?: "skip" | "pad";
  max_patch_count?: number;
  allow_upsampling?: boolean;
  /** Allowed downsample shortfall in target_mpp mode, within [0, 0.10]. */
  mpp_tolerance?: number;
}

export interface PatchGridPreviewRequest {
  extraction: PatchExtractionParams;
  roi?: ROISpec | null;
  tissue_mask_id?: string | null;
}

export interface PatchRecordSummary {
  patch_id: string;
  x_level0: number;
  y_level0: number;
  width_level0: number;
  height_level0: number;
  output_width: number;
  output_height: number;
  native_level: number;
  native_level_downsample: number;
  estimated_tissue_fraction: number;
  accepted: boolean;
  target_mpp_x?: number | null;
  target_mpp_y?: number | null;
  actual_mpp_x?: number | null;
  actual_mpp_y?: number | null;
}

export interface PatchGridPreviewResponse {
  extraction_id: string;
  slide_id: string;
  total_candidates: number;
  accepted_count: number;
  rejected_count: number;
  footprint_w: number;
  footprint_h: number;
  stride_x: number;
  stride_y: number;
  native_level: number;
  native_level_downsample: number;
  resolution_mode: "target_mpp" | "native_level";
  target_mpp_x?: number | null;
  target_mpp_y?: number | null;
  actual_mpp_x?: number | null;
  actual_mpp_y?: number | null;
  effective_mpp_x?: number | null;
  effective_mpp_y?: number | null;
  mpp_tolerance_applied?: boolean;
  roi?: ROISpec | null;
  patches: PatchRecordSummary[];
  truncated: boolean;
}

export interface PatchExtractionResponse {
  extraction_id: string;
  slide_id: string;
  patch_count: number;
  total_candidates: number;
  accepted_count: number;
  rejected_count: number;
  effective_mpp_x?: number | null;
  effective_mpp_y?: number | null;
  mpp_tolerance_applied?: boolean;
}

export async function generateTissueMask(
  slideId: string,
  params?: TissueDetectionParams,
): Promise<TissueMaskMetadata> {
  return jsonOrThrow(
    await fetch(`${API_BASE}/slides/${encodeURIComponent(slideId)}/tissue-mask`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(params ?? {}),
    }),
  );
}

export async function getTissueMask(
  slideId: string,
  maskId: string,
): Promise<TissueMaskMetadata> {
  return jsonOrThrow(
    await fetch(`${API_BASE}/slides/${encodeURIComponent(slideId)}/tissue-mask/${encodeURIComponent(maskId)}`),
  );
}

export function getTissueOverlayUrl(slideId: string, maskId: string): string {
  return `${API_BASE}/slides/${encodeURIComponent(slideId)}/tissue-mask/${encodeURIComponent(maskId)}/overlay`;
}

export async function previewPatchGrid(
  slideId: string,
  request: PatchGridPreviewRequest,
): Promise<PatchGridPreviewResponse> {
  return jsonOrThrow(
    await fetch(`${API_BASE}/slides/${encodeURIComponent(slideId)}/patches/preview`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(request),
    }),
  );
}

export async function extractPatches(
  slideId: string,
  request: PatchGridPreviewRequest,
): Promise<PatchExtractionResponse> {
  return jsonOrThrow(
    await fetch(`${API_BASE}/slides/${encodeURIComponent(slideId)}/patches/extract`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(request),
    }),
  );
}

export function getPatchPreviewUrl(
  slideId: string,
  extractionId: string,
  patchId: string,
): string {
  return `${API_BASE}/slides/${encodeURIComponent(slideId)}/patches/${encodeURIComponent(extractionId)}/preview/${encodeURIComponent(patchId)}`;
}

// ---- Phase 3: AI analysis (features, models, jobs, inference) --------------
export type ProcessingStatus = "queued" | "running" | "completed" | "failed";

export interface PatchExtractionSummary {
  extraction_id: string;
  status: "ready" | "stale" | "empty";
  patch_count: number;
  extraction_config: Record<string, unknown>;
  native_level: number;
  native_level_downsample: number;
  footprint?: { width: number; height: number } | null;
  roi?: ROISpec | null;
  tissue_mask_id?: string | null;
  resolution?: Record<string, unknown> | null;
  created_at?: string | null;
}

export interface EncoderInfo {
  encoder_id: string;
  encoder_version: string;
  display_name: string;
  category: string;
  pretraining_domain: string;
  embedding_dim: number;
  license: string;
  source: string;
  available: boolean;
  unavailable_reason?: string | null;
  // Phase 8 (D-31): library and licence fields. Optional so older backends keep working.
  library?: string;
  license_id?: string | null;
  license_url?: string | null;
  license_requires_acceptance?: boolean;
  license_accepted?: boolean | null;
  weights_size_bytes?: number | null;
}

export interface ModelInfo {
  model_id: string;
  status: "available" | "invalid";
  reason?: string | null;
  model_version?: string | null;
  architecture?: string | null;
  task_id?: string | null;
  task_name?: string | null;
  class_names: string[];
  encoder_id?: string | null;
  // Phase 8 (D-29/D-31): every encoder the model needs; empty/absent for single-encoder models (use encoder_id).
  encoder_ids?: string[];
  patch_extraction?: Record<string, unknown> | null;
  provenance?: string | null;
  created_at?: string | null;
  // Model-card summary (Phase 7, D-33). Null/absent when the checkpoint has no valid current card.
  variant?: string | null;
  honesty_level?: string | null;
  held_out_test_status?: "not_yet_evaluated" | "evaluated" | null;
  cv_estimate?: { metric: string; mean: number | null; ci95: [number | null, number | null] | null; label: string } | null;
  calibration_method?: string | null;
  scope_statement?: string | null;
  // Phase 9 (D-23/D-24): fusion from the checkpoint summary, the deployed flag and the card's verbatim qualifiers.
  // All optional so a Phase 8 backend keeps working. refit_note / calibration_note are rendered as plain text only.
  fusion?: string | null;
  deployed?: boolean;
  refit_note?: string | null;
  calibration_note?: string | null;
}

export interface JobInfo {
  job_id: string;
  job_type: "feature_extraction" | "inference" | string;
  slide_id: string;
  status: ProcessingStatus;
  stage?: string | null;
  progress_done?: number | null;
  progress_total?: number | null;
  message?: string | null;
  result?: Record<string, unknown> | null;
  error_code?: string | null;
  error_message?: string | null;
  created_at: string;
  started_at?: string | null;
  finished_at?: string | null;
  updated_at: string;
}

export interface FeatureCacheInfo {
  feature_id: string;
  extraction_id: string;
  patch_count: number;
  embedding_dim: number;
  encoder_id: string;
  encoder_version: string;
  encoder_category?: string | null;
  runtime?: Record<string, unknown> | null;
  created_at?: string | null;
}

export interface FeatureStatusResponse {
  feature_id: string;
  slide_id: string;
  extraction_id: string;
  encoder_id: string;
  status: ProcessingStatus;
  cache?: FeatureCacheInfo | null;
  job?: JobInfo | null;
  // Phase 8 (D-31): per-encoder detail for a multi-encoder request.
  feature_ids?: string[];
  encoder_ids?: string[];
  caches?: FeatureCacheInfo[];
}

export interface InferenceResult {
  inference_id: string;
  status: "completed";
  slide_id: string;
  slide_version: string;
  extraction_id: string;
  task_id: string | null;
  task_name: string | null;
  model_id: string;
  model_version: string;
  model_architecture: string;
  model_provenance: string;
  encoder_id: string;
  encoder_version: string;
  encoder_category?: string | null;
  feature_cache_id: string;
  feature_cache_hit: boolean;
  class_names: string[];
  predicted_class: string;
  predicted_index: number;
  class_probabilities: Record<string, number>;
  patch_count: number;
  attention_available: boolean;
  device: { device?: string; name?: string; fallback_reason?: string | null } & Record<string, unknown>;
  runtime: { total_seconds?: number; mil_inference_seconds?: number } & Record<string, unknown>;
  pipeline_version: string;
  disclaimer: string;
  created_at: string;
  // Temperature-calibrated output (R-30). Calibrated-ness is decided only by modelConfidence().
  calibration?: { method: string; temperature: number; source: string } | null;
  calibrated_class_probabilities?: Record<string, number> | null;
  // D-37 display strings ("82.1%") rendered by the backend (format_confidence_percent); the panel shows these
  // verbatim and never formats a number itself. null/absent => the panel shows "n/a".
  class_probabilities_display?: Record<string, string> | null;
  calibrated_class_probabilities_display?: Record<string, string> | null;
  // Phase 9 result schema 1.1 (D-23/D-24): one entry per contract part, in contract order. All optional so a stored
  // 1.0.0 result still type-checks; no calibrated-ness field here (R-30: modelConfidence() decides that).
  encoder_ids?: string[];
  feature_cache_ids?: string[];
  feature_cache_hits?: boolean[];
  bag_feature_key?: string | null;
  model_fusion?: string | null;
  class_logits?: Record<string, number> | null;
  has_class_contribution?: boolean;
  class_contribution_residual_max?: number | null;
  attention_schema_version?: string | null;
}

/**
 * Model confidence of the predicted class and whether it is temperature-calibrated (D-34, R-30).
 * Mirrors `wsi_ai.inference.results.model_confidence`: calibrated iff `calibrated_class_probabilities`
 * is present and non-null; otherwise the raw softmax is used (also covers legacy results).
 * This is the only rule the UI uses to decide calibrated-ness.
 */
export function modelConfidence(result: InferenceResult) {
  const probs = result.calibrated_class_probabilities;
  const calibrated = probs != null;
  const value = calibrated ? probs[result.predicted_class] : result.class_probabilities[result.predicted_class];
  return { value, calibrated };
}

export interface InferenceStatusResponse {
  inference_id: string;
  slide_id: string;
  model_id: string;
  feature_id: string;
  // Phase 9 (D-24): every feature cache id of a multi-encoder prediction (empty/absent for one encoder).
  feature_ids?: string[];
  status: ProcessingStatus;
  result?: InferenceResult | null;
  job?: JobInfo | null;
}

export interface AnalysisStatusResponse {
  slide_id: string;
  patch_extractions: PatchExtractionSummary[];
  feature_caches: FeatureCacheInfo[];
  encoders: EncoderInfo[];
  models: ModelInfo[];
  active_jobs: JobInfo[];
  recent_jobs: JobInfo[];
  inference_results: InferenceResult[];
  model_unavailable_message: string;
}

export interface ExtractionOverrides {
  device?: "auto" | "cpu" | "cuda";
  precision?: "auto" | "fp32" | "fp16" | "bf16";
  batch_size?: number;
  num_workers?: number;
}

function postJson(url: string, body: unknown): Promise<Response> {
  return fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

export async function fetchAnalysisStatus(slideId: string): Promise<AnalysisStatusResponse> {
  return jsonOrThrow(await fetch(`${API_BASE}/slides/${encodeURIComponent(slideId)}/analysis-status`));
}

export async function startFeatureExtraction(
  slideId: string,
  request: { extraction_id: string; encoder_id?: string; encoder_ids?: string[] } & ExtractionOverrides,
): Promise<FeatureStatusResponse> {
  return jsonOrThrow(await postJson(`${API_BASE}/slides/${encodeURIComponent(slideId)}/features/extract`, request));
}

export async function startPrediction(
  slideId: string,
  request: { extraction_id: string; model_id: string } & ExtractionOverrides,
): Promise<InferenceStatusResponse> {
  return jsonOrThrow(await postJson(`${API_BASE}/slides/${encodeURIComponent(slideId)}/predict`, request));
}

export async function fetchInference(inferenceId: string): Promise<InferenceStatusResponse> {
  return jsonOrThrow(await fetch(`${API_BASE}/inference/${encodeURIComponent(inferenceId)}`));
}

export async function fetchJob(jobId: string): Promise<JobInfo> {
  return jsonOrThrow(await fetch(`${API_BASE}/jobs/${encodeURIComponent(jobId)}`));
}

// ---- Phase 10: explainability, screening and safety texts -------------------

/** Safety texts served by the backend (D-46). Only lang, texts and unverified_keys are required, so Phase 14's merged response still type-checks. */
export interface SafetyTextsPayload {
  lang: "en" | "vi";
  texts: Record<string, string>;
  unverified_keys: string[];
  schema_version?: string;
  version?: string;
  sha256?: string;
  review?: { status: string; reviewer: string | null; reviewed_at: string | null };
}

export async function fetchSafetyTexts(lang: "en" | "vi"): Promise<SafetyTextsPayload> {
  return jsonOrThrow(await fetch(`${API_BASE}/assistant/safety-texts?lang=${lang}`));
}
