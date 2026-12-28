/**
 * The URL scheme (Phase 22):
 *   /                              slide library
 *   /slides/:slideId               viewer with the processing panel
 *   /slides/:slideId/analysis      AI analysis panel
 *   /slides/:slideId/results       screening results and assistant
 * `?model=<model_id>` names the model the user chose; without it the deployed model is shown.
 */
export type WorkspaceView = "processing" | "analysis" | "screening";

export const MODEL_PARAM = "model";
export const LIBRARY_PATH = "/";
/** One pattern for every view, so changing view never remounts the viewer. */
export const WORKSPACE_ROUTE = "/slides/:slideId/:view?";

const VIEW_SEGMENTS: Record<WorkspaceView, string> = { processing: "", analysis: "analysis", screening: "results" };

/** The view a URL segment names, or null for an unknown one (shown as "page not found", never silently replaced). */
export function viewFromSegment(segment: string | undefined): WorkspaceView | null {
  if (segment === undefined) return "processing";
  if (segment === VIEW_SEGMENTS.analysis) return "analysis";
  if (segment === VIEW_SEGMENTS.screening) return "screening";
  return null;
}

export function slidePath(slideId: string, view: WorkspaceView = "processing"): string {
  const base = `/slides/${encodeURIComponent(slideId)}`;
  return VIEW_SEGMENTS[view] === "" ? base : `${base}/${VIEW_SEGMENTS[view]}`;
}
