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
  data_dir: string;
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
  roi?: ROISpec | null;
  patches: PatchRecordSummary[];
  truncated: boolean;
}

export interface PatchExtractionResponse {
  extraction_id: string;
  slide_id: string;
  output_dir: string;
  patch_count: number;
  total_candidates: number;
  accepted_count: number;
  rejected_count: number;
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
