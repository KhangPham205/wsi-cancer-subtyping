import { fetchModelCard } from "../../services/api";
import type { ModelCardView } from "../../services/api";
import { useKeyedResource } from "./useKeyedResource";

export interface ModelCardResource {
  data: ModelCardView | null;
  error: Error | null;
  loading: boolean;
}

/**
 * The `model-card-view/1` of the selected model (D-20, D-38). No model id, no request. A 404 error means "no card
 * registered" and a 409 means "card invalid"; `deriveScreeningState` maps both to the `cardStatus` attribute.
 */
export function useModelCard(modelId: string | null | undefined): ModelCardResource {
  const key = typeof modelId === "string" && modelId.length > 0 ? modelId : null;
  return useKeyedResource<ModelCardView>(key, () => fetchModelCard(modelId as string));
}
