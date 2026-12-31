import type { HeatmapGrid } from "../features/wsi-viewer/heatmapLayer";

// Same-origin /api requests. In dev, Vite proxies /api -> http://localhost:8000
// (see vite.config.ts). In preview/build, serve the backend behind the same origin
// or reverse-proxy /api to it. No hardcoded machine-specific URLs, no CDN.
const API_BASE = "/api";

export interface SlideSummary {
  slide_id: string;
  display_name: string;
  file_size_bytes: number;
  status: "ready" | "missing" | "unsupported" | "error";
  // Phase 20E-01 U5: "development" for slides of the TCGA development cohort; absent otherwise.
  cohort_partition?: "development" | null;
  // Phase 22: null or absent when the server could not tell. "ready": a result exists for the current slide file.
  analysis_state?: "not_analysed" | "running" | "ready" | null;
  // Model whose result to open: the deployed model if it has one, else the newest result.
  result_model_id?: string | null;
  // Phase 23: true only for a slide uploaded from the browser.
  can_delete?: boolean;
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
  /** "development": the models were trained on this slide. */
  cohort_partition?: "development" | null;
}

export interface HealthResponse {
  status: string;
  openslide_version: string | null;
  slides_count: number;
  app_version: string;
  data_dir_ok: boolean;
}

/** Sent on the window when the server says there is no session any more; AuthGate then shows the sign-in page. */
export const SIGNED_OUT_EVENT = "wsi:signed-out";

/** The error of a refused request, from its JSON body when it has one. */
export function apiErrorFrom(body: unknown, status: number): ApiError {
  const error = (body as { error?: { code?: string; detail?: string } } | null)?.error;
  if (error?.code === "not_signed_in") window.dispatchEvent(new Event(SIGNED_OUT_EVENT));
  return new ApiError(error?.detail ?? `Request failed (${status})`, error?.code ?? "http_error", status);
}

export async function jsonOrThrow<T>(resp: Response): Promise<T> {
  if (!resp.ok) {
    let body: unknown = null;
    try {
      body = await resp.json();
    } catch {
      /* non-JSON error body */
    }
    throw apiErrorFrom(body, resp.status);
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

/** Library thumbnail, rendered by the server from the slide pyramid (never the embedded label photo). */
export function buildThumbnailUrl(slideId: string): string {
  return `${API_BASE}/slides/${encodeURIComponent(slideId)}/thumbnail.jpg`;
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

/** `ModelInfo.held_out_roc_auc` (16 D-35): the held-out ROC-AUC with its CI, counts and the D-01 label. Each part may be null. */
export interface HeldOutRocAuc {
  value: number | null;
  ci95: [number, number] | null;
  n_patients: number | null;
  n_institutions: number | null;
  label: string | null;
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
  // Phase 16 (D-35, UI-SPEC O1): the evaluated held-out block of a model-card/1.2 card, null or absent otherwise.
  // All optional so a Phase 15 backend keeps working; a number is never shown without its CI (see features/screening/heldOut.ts).
  held_out_roc_auc?: HeldOutRocAuc | null;
  held_out_test_access_count?: number | null;
  held_out_rerun_count?: number | null;
  cv_estimate?: { metric: string; mean: number | null; ci95: [number | null, number | null] | null; label: string } | null;
  calibration_method?: string | null;
  scope_statement?: string | null;
  // Phase 9 (D-23/D-24): fusion from the checkpoint summary, the deployed flag and the card's verbatim qualifiers.
  // All optional so a Phase 8 backend keeps working. refit_note / calibration_note are rendered as plain text only.
  fusion?: string | null;
  deployed?: boolean;
  refit_note?: string | null;
  calibration_note?: string | null;
  // Phase 20D-D5: experimental registration — visible next to the deployed model, never the deployed claim.
  // All optional so an older backend keeps working.
  experimental?: boolean;
  inference_override_note?: string | null;
  // Phase 20E-01 U1: readable model names derived by the backend from the card and contract.
  // All optional so an older backend keeps working (the UI falls back to model_id).
  display_label?: string | null;
  variant_id?: string | null;
  mixer?: string | null;
  role?: "deployed" | "baseline" | "experimental" | null;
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
  // Phase 14 (14-01 D-08): lane scheduling metadata (optional so older backends keep working).
  priority?: number | null;
  lane?: "gpu" | "cpu" | null;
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

export function postJson(url: string, body: unknown): Promise<Response> {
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

/** The whole analysis in one request: tissue and patches on the server, then one background job. */
export async function startAnalysis(slideId: string, modelId: string): Promise<InferenceStatusResponse> {
  return jsonOrThrow(await postJson(`${API_BASE}/slides/${encodeURIComponent(slideId)}/analyze`, { model_id: modelId }));
}

export async function cancelJob(jobId: string): Promise<JobInfo> {
  return jsonOrThrow(await postJson(`${API_BASE}/jobs/${encodeURIComponent(jobId)}/cancel`, {}));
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

// Types below were written contract-first from the Phase 10 CONTEXT payload specs (D-13/14/20/21/46/57); the real
// backend cross-checks them in the Phase 10 E2E and seeded-smoke plans.

/** Sanity bound on every inference id placed in a URL (path-injection guard, T-10-15-01). */
export const INFERENCE_ID_RE = /^inf_[0-9a-f]{16}$/;

/** Throws ApiError("invalid_id") for anything that is not an inference id, before any request or URL is built. */
export function guardInferenceId(id: string): string {
  if (typeof id !== "string" || !INFERENCE_ID_RE.test(id)) {
    throw new ApiError("invalid_id", "invalid_id", 0);
  }
  return id;
}

/** Heatmap layer: the attention itself or one class's signed contribution. */
export type HeatmapLayer = "attention" | `contribution:${string}`;
export type HeatmapNorm = "rank" | "linear";

/** Concentration statistics of the attention distribution (D-13 `stats`). */
export interface ConcentrationStats {
  n: number;
  effective_patches: number;
  effective_fraction: number;
  top10_mass: number;
  max_attention: number;
  uniform_attention: number;
  near_uniform: boolean;
}

/** One ranked patch (D-13 `top_k`, `bottom_k`, `contribution_top`). */
export interface PatchRankEntry {
  rank: number;
  patch_index: number;
  patch_id: string;
  x_level0: number;
  y_level0: number;
  width_level0: number;
  height_level0: number;
  attention: number;
  rank_pct: number;
}

/** Colour legend of one heatmap layer. */
export interface LegendSpec {
  cmap: string;
  stops: string[];
  norm: string;
}

export interface AttentionSummary {
  schema_version: "attention-summary/1";
  inference_id: string;
  slide_id: string;
  pipeline_version: string;
  patch_count: number;
  grid: HeatmapGrid;
  layers: string[];
  has_class_contribution: boolean;
  stats: ConcentrationStats;
  top_k: PatchRankEntry[];
  bottom_k: PatchRankEntry[];
  contribution_top: Record<string, PatchRankEntry[]> | null;
  legend: { attention: LegendSpec; contribution: LegendSpec | null };
  renderer_version: string;
  synthetic: boolean;
}

/** Per-cell arrays in manifest-row order, so the array index is the patch_index (D-14). */
export interface AttentionCells {
  schema_version: "attention-cells/1";
  layer: string;
  n: number;
  cols: number;
  rows: number;
  cell: number[];
  rank: number[];
  value: number[];
}

/**
 * One flattened held-out metric of the card view (16 D-35, UI-SPEC "Typed data contract"). `value` is a finite number or null and
 * `ci95` two finite numbers or null (an undefined metric states a `reason`); the other fields are present only when the card leaf had them.
 */
export interface HeldOutMetricEntry {
  value: number | null;
  ci95: [number, number] | null;
  ci_method?: string | null;
  reason?: string | null;
  n_patients?: number;
}

/** True when `x` has the shape of a flattened metric entry: an object with a number-or-null `value` and a null-or-two-number `ci95`. */
export function isHeldOutMetricEntry(x: unknown): x is HeldOutMetricEntry {
  if (typeof x !== "object" || x === null || Array.isArray(x)) {
    return false;
  }
  const entry = x as Record<string, unknown>;
  if (!("value" in entry) || !("ci95" in entry)) {
    return false;
  }
  const valueOk = entry.value === null || typeof entry.value === "number";
  const ci = entry.ci95;
  const ciOk = ci === null || (Array.isArray(ci) && ci.length === 2 && ci.every((bound) => typeof bound === "number"));
  return valueOk && ciOk;
}

/** An attention-check statistic of the card block: a bare number, or `{ value, ci95 }` (UI-SPEC O2). */
export type HeldOutAttentionNumber = number | { value: number | null; ci95?: [number, number] | null } | null;

/** The attention checks of the evaluated block (D-22); null on a card whose weights were not checked (UI-SPEC S8). */
export interface HeldOutAttentionChecks {
  randomisation_median_rho?: HeldOutAttentionNumber;
  deletion_d_q10?: HeldOutAttentionNumber;
  fold_stability_median_rho?: HeldOutAttentionNumber;
  /** Median rho with the attention head re-initialised and the instance encoder kept (16-30; present on a re-applied card only). */
  attention_uv_median_rho?: HeldOutAttentionNumber;
  /** Level tokens of the card (16-31 allowlists them; the UI only selects a catalogue key from them, never renders one). */
  randomisation_stage?: string | null;
  randomisation_level?: string | null;
  attention_uv_level?: string | null;
  caveat?: string | null;
  [extra: string]: unknown;
}

/**
 * Held-out test block of the card view. `status`, `text` and `test_access_count` are always present (the Phase 10 shape); an
 * evaluated model-card/1.2 block adds the named optional fields and the flattened metric entries (16-14: unset fields are omitted,
 * not null). `pr_auc_<CLASS>` entries and any future key stay under the index signature, so unknown fields are tolerated (D-36).
 */
export interface HeldOutTestView {
  status: string;
  text: string;
  test_access_count: number;
  label?: string | null;
  rerun_count?: number | null;
  evaluated_at?: string | null;
  test_run_id?: string | null;
  subject_sha256_prefix?: string | null;
  lock_file_sha256_after_prefix?: string | null;
  member_weights_sha256_prefix?: string | null;
  n_patients?: number | null;
  n_slides?: number | null;
  n_institutions?: number | null;
  class_counts?: Record<string, number> | null;
  calibration_note?: string | null;
  comparison_note?: string | null;
  /** Backend-authored; not rendered (the catalogue string `modelcard.held_out.small_n` is). */
  small_n_note?: string | null;
  /** Shape assumed (UI-SPEC O6): `{ note }` or null. */
  shortcut_review?: { note: string | null; [extra: string]: unknown } | null;
  attention_checks?: HeldOutAttentionChecks | null;
  attention_checks_reason?: string | null;
  // The flattened metric entries (`roc_auc`, `balanced_accuracy`, `accuracy`, `accuracy_wilson`, `macro_f1`, `pr_auc_<CLASS>`,
  // `<brier|nll|ece_em5|ece_ew10>_<before|after>_t`) stay under the index signature as `unknown`: the UI never trusts their shape and
  // reads them through `isHeldOutMetricEntry` / `buildHeldOutRows`, so a malformed entry renders n/a instead of failing to compile or run.
  [extra: string]: unknown;
}

/** `model-card-view/1` (D-20), tolerant of the real V0 card (research F3): nullable sections, dict-or-number n_patients, null n_slides. */
export interface ModelCardView {
  schema_version: "model-card-view/1";
  model_id: string;
  model_version: string | null;
  created_at: string | null;
  weights_sha256_prefix: string | null;
  variant: string | null;
  architecture: { name: string | null; description: string | null } | null;
  encoders: Array<{
    encoder_id: string;
    encoder_version: string | null;
    license: string | null;
    category: string | null;
    note: string | null;
  }>;
  task: {
    task_id: string | null;
    task_name: string | null;
    class_names: string[];
    class_display_names: Record<string, Record<string, string>>;
    vi_status: string | null;
    scope_statement: { en: string | null; vi: string | null } | null;
  } | null;
  training_data: {
    dataset: string | null;
    source: string | null;
    gdc_data_release: string | null;
    label_source: string | null;
    n_patients: Record<string, number> | number | null;
    n_slides: number | null;
    n_institutions: number | null;
  } | null;
  protocol: Record<string, unknown> | null;
  metrics: { cv: Record<string, unknown> | null; held_out_test: HeldOutTestView } | null;
  cv_estimate: {
    metric: string | null;
    mean: number | null;
    ci95: [number | null, number | null] | null;
    label: string | null;
  } | null;
  calibration: Record<string, unknown> | null;
  bias_checks: Record<string, unknown> | null;
  honesty_level: string | null;
  honesty_note: string | null;
  limitations: string[];
  provenance: {
    git_commit: string | null;
    git_dirty: boolean | null;
    cv_run_id: string | null;
    refit_run_id: string | null;
    task_config_sha256: string | null;
  } | null;
}

export interface ScreeningPrediction {
  predicted_class: string;
  class_names: string[];
  class_display_names: Record<string, string>;
  class_display_unverified: boolean;
  confidence: Record<string, number>;
  predicted_confidence: number;
  confidence_kind: "calibrated" | "uncalibrated";
  raw_probabilities: Record<string, number> | null;
  calibration: { method: string; temperature?: number | null; source: string } | null;
  /** Always null in v1: no confidence bands without card thresholds (D-22). */
  band: { label: "low" | "moderate" | "high" } | null;
}

/** `screening/1` (D-21). */
export interface ScreeningResponse {
  schema_version: "screening/1";
  inference_id: string;
  slide_id: string;
  model_id: string;
  language: "en" | "vi";
  synthetic: boolean;
  honesty_level: "TRAINED-ON-REAL" | "SYNTHETIC-TESTED" | null;
  prediction: ScreeningPrediction;
  scope_text: string;
  scope_source: string;
  texts_version: string;
  texts_sha256: string;
  model_card: {
    available: boolean;
    reason: string | null;
    summary: {
      model_version: string | null;
      architecture_description: string | null;
      encoders: Array<{ encoder_id: string; license: string | null; note: string | null }>;
      held_out_test_text: string | null;
      cv_roc_auc: { mean: number | null; ci95: [number | null, number | null] | null; label: string | null } | null;
      calibration_method: string | null;
    } | null;
  };
  heatmap: {
    available: boolean;
    reason: string | null;
    has_class_contribution?: boolean;
    layers?: string[];
    patch_count?: number;
  };
  pipeline_version: string;
  disclaimer: string;
}

/** `about-data/1` (D-57): rendered verbatim, never copied into the frontend. */
export interface AboutData {
  schema_version: "about-data/1";
  acknowledgement: string;
  gdc_citation: string;
}

export interface HeatmapParams {
  layer?: HeatmapLayer;
  norm?: HeatmapNorm;
  topPct?: 100 | 50 | 20 | 10;
}

function heatmapQuery(params: HeatmapParams): string {
  const layer = params.layer ?? "attention";
  const norm = params.norm ?? "rank";
  const topPct = params.topPct ?? 100;
  return `layer=${encodeURIComponent(layer)}&norm=${norm}&top_pct=${topPct}`;
}

function inferenceUrl(inferenceId: string, tail: string): string {
  return `${API_BASE}/inference/${guardInferenceId(inferenceId)}/${tail}`;
}

export async function fetchScreening(inferenceId: string, lang: "en" | "vi"): Promise<ScreeningResponse> {
  const url = inferenceUrl(inferenceId, `screening?lang=${lang}`);
  return jsonOrThrow(await fetch(url));
}

export async function fetchModelCard(modelId: string): Promise<ModelCardView> {
  return jsonOrThrow(await fetch(`${API_BASE}/models/${encodeURIComponent(modelId)}/card`));
}

export async function fetchAttentionSummary(
  inferenceId: string,
  options: { k?: number; bottom?: number } = {},
): Promise<AttentionSummary> {
  const url = inferenceUrl(inferenceId, `attention/summary?k=${options.k ?? 8}&bottom=${options.bottom ?? 4}`);
  return jsonOrThrow(await fetch(url));
}

export async function fetchAttentionCells(inferenceId: string, layer: HeatmapLayer): Promise<AttentionCells> {
  const url = inferenceUrl(inferenceId, `attention/cells?layer=${encodeURIComponent(layer)}`);
  return jsonOrThrow(await fetch(url));
}

export async function fetchAboutData(): Promise<AboutData> {
  return jsonOrThrow(await fetch(`${API_BASE}/about/data`));
}

/** Same-origin URL of the RGBA heatmap PNG (cols x rows, one pixel per cell) for an <img> or canvas source. */
export function heatmapPngUrl(inferenceId: string, params: HeatmapParams = {}): string {
  return inferenceUrl(inferenceId, `heatmap.png?${heatmapQuery(params)}`);
}

/** Same-origin URL of the slide overview JPEG; the heatmap parameters apply only to the heatmap variant. */
export function overviewUrl(
  inferenceId: string,
  options: { variant?: "original" | "heatmap"; maxSize?: number } & HeatmapParams = {},
): string {
  const variant = options.variant ?? "original";
  const base = `overview.jpg?variant=${variant}&max_size=${options.maxSize ?? 1024}`;
  return inferenceUrl(inferenceId, variant === "heatmap" ? `${base}&${heatmapQuery(options)}` : base);
}

/** Same-origin URL of one patch thumbnail (manifest-backed, D-16). */
export function patchImageUrl(inferenceId: string, patchIndex: number, size: 128 | 256 = 128): string {
  guardInferenceId(inferenceId);
  if (!Number.isInteger(patchIndex) || patchIndex < 0) {
    throw new ApiError("invalid_patch_index", "invalid_patch_index", 0);
  }
  return inferenceUrl(inferenceId, `patches/${patchIndex}/image?size=${size}`);
}
