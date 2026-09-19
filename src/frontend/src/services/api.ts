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
