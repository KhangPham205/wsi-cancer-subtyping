import { INFERENCE_ID_RE, fetchAttentionSummary } from "../../services/api";
import type { AttentionSummary } from "../../services/api";
import { useKeyedResource } from "./useKeyedResource";

export interface AttentionSummaryResource {
  data: AttentionSummary | null;
  error: Error | null;
  loading: boolean;
}

/**
 * The `attention-summary/1` of one inference (D-13): grid, stats, top-k and the legend. Fetched only for a valid inference id.
 * A 409 `stale_inference` maps to the stale row and a 409 `heatmap_unavailable` to "ready, heatmap unavailable" in
 * `deriveScreeningState`; the summary is data only and never turns the heatmap on (D-39).
 */
export function useAttentionSummary(inferenceId: string | null | undefined): AttentionSummaryResource {
  const valid = typeof inferenceId === "string" && INFERENCE_ID_RE.test(inferenceId);
  return useKeyedResource<AttentionSummary>(valid ? inferenceId : null, () => fetchAttentionSummary(inferenceId as string));
}
