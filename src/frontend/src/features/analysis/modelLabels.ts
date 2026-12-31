import type { ModelInfo } from "../../services/api";

/**
 * Readable model names (20E-01 U1). The backend derives `display_label` and `variant_id`
 * from the validated card and the checkpoint contract; when an older backend does not
 * send them, the raw `model_id` is shown instead of an invented label.
 */
export function modelLabel(model: ModelInfo): string {
  return model.display_label ?? model.model_id;
}

/** Short model id for compact surfaces: the card/contract variant, else the raw model id. */
export function modelShortId(model: ModelInfo): string {
  return model.variant_id ?? model.model_id;
}
