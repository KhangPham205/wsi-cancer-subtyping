/**
 * The URL scheme (Phase 22):
 *   /                              slide library
 *   /slides/:slideId               viewer with the processing panel
 *   /slides/:slideId/analysis      AI analysis panel
 *   /slides/:slideId/results       result summary; /heatmap, /assistant, /report and /model are its other sections
 * `?model=<model_id>` names the model the user chose; without it the deployed model is shown.
 */
export type WorkspaceView = "processing" | "analysis" | "screening";

export const MODEL_PARAM = "model";
export const LIBRARY_PATH = "/";
/** One pattern for every view, so changing view or section never remounts the viewer. */
export const WORKSPACE_ROUTE = "/slides/:slideId/:view?/:section?";

export const RESULT_SECTIONS = ["summary", "heatmap", "assistant", "report", "model"] as const;
export type ResultSection = (typeof RESULT_SECTIONS)[number];

const VIEW_SEGMENTS: Record<WorkspaceView, string> = { processing: "", analysis: "analysis", screening: "results" };

/** What the URL segments name, or null for an unknown one (shown as "page not found", never silently replaced). */
export function parseView(
  view: string | undefined,
  section: string | undefined,
): { view: WorkspaceView; section: ResultSection } | null {
  if (view === VIEW_SEGMENTS.screening) {
    if (section === undefined) return { view: "screening", section: "summary" };
    const known = RESULT_SECTIONS.find((s) => s === section && s !== "summary"); // the summary has one address only
    return known ? { view: "screening", section: known } : null;
  }
  if (section !== undefined) return null;
  if (view === undefined) return { view: "processing", section: "summary" };
  return view === VIEW_SEGMENTS.analysis ? { view: "analysis", section: "summary" } : null;
}

export function slidePath(slideId: string, view: WorkspaceView = "processing", section: ResultSection = "summary"): string {
  const parts = ["", "slides", encodeURIComponent(slideId), VIEW_SEGMENTS[view]];
  if (view === "screening" && section !== "summary") parts.push(section);
  return parts.filter((part, i) => i === 0 || part !== "").join("/");
}
