import type { ScreeningResponse } from "../../services/api";
import type { AssistantStatus } from "./types";

/**
 * The 13 ranked availability reasons (Phase 15, D-31). Reason names 6-12
 * are read from `status.reasons[]` verbatim (Phase 14 D-37/D-38 codes);
 * the UI never re-derives them from `llm.state` or `index.state`.
 */
export type AvailabilityReason =
  | "model_unavailable"
  | "no_inference"
  | "inference_stale"
  | "synthetic_refused"
  | "inference_pipeline_stale"
  | "assistant_disabled"
  | "llm_unavailable"
  | "llm_unsupported_version"
  | "llm_model_missing"
  | "llm_digest_mismatch"
  | "index_unavailable"
  | "index_incompatible"
  | "status_unknown";

const STATUS_REASONS: readonly AvailabilityReason[] = [
  "assistant_disabled",
  "llm_unavailable",
  "llm_unsupported_version",
  "llm_model_missing",
  "llm_digest_mismatch",
  "index_unavailable",
  "index_incompatible",
];

export interface AvailabilityInput {
  /** Currently selected inference id, or null when no inference is selected. */
  inferenceId: string | null;
  /** The `screening/1` payload for the inference, or null when absent. */
  screening: ScreeningResponse | null;
  /** False when no trained model is registered (Phase 14 `model_unavailable`). */
  modelAvailable: boolean;
  /** The `assistant-status/1` snapshot, or null while it is loading. */
  status: AssistantStatus | null;
  /** True when the status fetch failed. */
  statusError: boolean;
  /** Per-`inference_id` 409 `stale_inference` flag (Task 0: `screening/1` carries no `stale` field). */
  inferenceStale: boolean;
  /** Per-`inference_id` 409 `inference_pipeline_stale` flag (R-47; XR-07). */
  pipelineStale: boolean;
}

export interface Availability {
  /** Null when insight generation is allowed. */
  insight: AvailabilityReason | null;
  /** Null when asking follow-ups is allowed. */
  qa: AvailabilityReason | null;
  /** Null when report creation is allowed (disabled only by reasons 1-5). */
  report: AvailabilityReason | null;
  /** Never a disabling reason: the GPU is busy, so the request queues. */
  queued: boolean;
  /** The model is cold and loads on first use. */
  coldHint: boolean;
}

function statusReason(status: AssistantStatus | null): AvailabilityReason | null {
  if (status === null) {
    return null;
  }
  for (const reason of STATUS_REASONS) {
    if (status.reasons.includes(reason)) {
      return reason;
    }
  }
  return null;
}

/** Pre-detect R-47 staleness from `status.versions.inference_pipeline` (Task 0 confirmed Phase 14 exposes it). */
function preDetectedPipelineStale(
  screening: ScreeningResponse | null,
  status: AssistantStatus | null,
): boolean {
  if (screening === null || status === null) {
    return false;
  }
  if (screening.synthetic) {
    return false;
  }
  if (status.test_mode.fake_provider || status.test_mode.fixture_retriever) {
    return false;
  }
  const current = status.versions.inference_pipeline;
  if (typeof current !== "string" || current === "") {
    return false;
  }
  return screening.pipeline_version !== current;
}

function isBusy(status: AssistantStatus | null): boolean {
  if (status === null) {
    return false;
  }
  if (status.llm.state === "busy_gpu") {
    return true;
  }
  return status.gpu.state.startsWith("busy");
}

function isCold(status: AssistantStatus | null): boolean {
  if (status === null) {
    return false;
  }
  return status.llm.state === "ready_cold";
}

/**
 * Rank the D-31 reasons. `pipelineStale` is remembered per `inference_id`
 * by the owner (AssistantSection) until the selection changes; Ask stays
 * disabled for reasons 6-13 even though router-terminal answers would work
 * (deliberate UX choice, D-31).
 */
export function assistantAvailability(input: AvailabilityInput): Availability {
  const { inferenceId, screening, modelAvailable, status, statusError, inferenceStale, pipelineStale } =
    input;
  const queued = isBusy(status);
  const coldHint = isCold(status);

  let blocking: AvailabilityReason | null = null;
  if (!modelAvailable) {
    blocking = "model_unavailable";
  } else if (inferenceId === null) {
    blocking = "no_inference";
  } else if (inferenceStale) {
    blocking = "inference_stale";
  } else if (
    screening !== null &&
    screening.synthetic &&
    status !== null &&
    !status.test_mode.synthetic_models_allowed
  ) {
    blocking = "synthetic_refused";
  } else if (pipelineStale || preDetectedPipelineStale(screening, status)) {
    blocking = "inference_pipeline_stale";
  } else {
    blocking = statusReason(status);
    if (blocking === null && statusError) {
      blocking = "status_unknown";
    }
  }

  const reportBlocking =
    blocking === "model_unavailable" ||
    blocking === "no_inference" ||
    blocking === "inference_stale" ||
    blocking === "synthetic_refused" ||
    blocking === "inference_pipeline_stale"
      ? blocking
      : null;

  // R-47 router-terminal exemption: a stale pipeline disables insight and
  // report only; Q&A stays enabled for template answers (D-31, XR-07).
  const qaBlocking = blocking === "inference_pipeline_stale" ? null : blocking;

  return { insight: blocking, qa: qaBlocking, report: reportBlocking, queued, coldHint };
}

/**
 * Next value of the per-`inference_id` pipeline-stale flag: a 409
 * `inference_pipeline_stale` sets it; a selection change resets it (XR-07).
 */
export function nextPipelineStale(
  prev: { inferenceId: string | null; stale: boolean } | null,
  inferenceId: string | null,
  conflict409: boolean,
): { inferenceId: string | null; stale: boolean } {
  if (prev !== null && prev.inferenceId === inferenceId) {
    return { inferenceId, stale: prev.stale || conflict409 };
  }
  return { inferenceId, stale: conflict409 };
}
