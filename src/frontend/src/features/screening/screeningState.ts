/**
 * The honest Screening state matrix (D-34, D-36) as one pure function.
 *
 * `deriveScreeningState` maps what the lifted AnalysisPanel selection and the Screening requests returned onto exactly one
 * row of the D-36 matrix. A predicted subtype, a confidence or a heatmap is only ever allowed in the `ready` row, which needs a
 * fresh completed inference whose screening response arrived: every pre-inference, stale, loading or failed situation maps to
 * its own row with the output hidden (P6, T-10-18-01). The function reads no browser globals and fetches nothing.
 */

import type { MessageKey } from "../../i18n";
import { ApiError } from "../../services/api";
import type {
  AnalysisStatusResponse,
  InferenceResult,
  JobInfo,
  ModelCardView,
  ModelInfo,
  PatchExtractionSummary,
  SafetyTextsPayload,
  ScreeningResponse,
} from "../../services/api";

/**
 * What the Screening tab reuses from AnalysisPanel's single polling loop (D-34). `extraction`, `model` and `result` are the
 * values AnalysisPanel itself derived (selected extraction, selected available model, the result for that pair), so nothing is
 * fetched or derived twice.
 */
export interface AnalysisSelection {
  slideId: string | null;
  status: AnalysisStatusResponse | null;
  loadError: string | null;
  extraction: PatchExtractionSummary | null;
  model: ModelInfo | null;
  result: InferenceResult | null;
  activeInferenceJob: JobInfo | null;
  /** True when every feature cache the selected model needs exists for the selected extraction (Phase 8 `allFeaturesCached`). */
  featureCacheReady: boolean;
}

export type ScreeningStateName =
  | "texts_unavailable"
  | "no_slide"
  | "loading"
  | "load_error"
  | "stale"
  | "no_patch_data"
  | "no_model"
  | "inference_running"
  | "no_inference"
  | "screening_error"
  | "ready";

/**
 * The D-36 precedence, first match wins. `loading` and `load_error` share rank 3; within it texts-pending and a pending analysis
 * status are `loading`, a status load failure is `load_error`. A `loading` row can also appear just before `screening_error` when
 * a result exists but its screening response has not arrived yet (it must not show output yet, and it must not hide the
 * earlier rows, which describe why there is no fresh result).
 */
export const SCREENING_STATE_PRECEDENCE: readonly ScreeningStateName[] = [
  "texts_unavailable",
  "no_slide",
  "loading",
  "load_error",
  "stale",
  "no_patch_data",
  "no_model",
  "inference_running",
  "no_inference",
  "screening_error",
  "ready",
];

export type HeatmapAvailability = "shown" | "hidden" | "unavailable";
export type CardStatus = "ok" | "missing" | "invalid" | "loading";

export interface ScreeningView {
  state: ScreeningStateName;
  /** True only in the `ready` row of a synthetic (test-mode) inference. */
  synthetic: boolean;
  /** `shown` is only possible in `ready`; `unavailable` carries `heatmapReason`; every other row is `hidden`. */
  heatmap: HeatmapAvailability;
  cardStatus: CardStatus;
  /** Catalogue key of the row's message; null in `ready`, which renders the output instead. */
  reasonKey: MessageKey | null;
  /** Backend heatmap reason code (for `heatmap.reason.<code>`) when `heatmap` is `unavailable`. */
  heatmapReason: string | null;
  /** `no_inference` only: no feature cache exists yet, so the row also tells the user to extract features first. */
  extractFirst: boolean;
  /** `inference_running` only: the active job's progress label, the `{step}` of the message. */
  step: string | null;
}

export interface ScreeningStateInput {
  selection: AnalysisSelection;
  /** The `screening/1` response for the selected inference and the current language, or null while absent. */
  screening: ScreeningResponse | null;
  screeningError: Error | null;
  /** Error of the attention-summary request (409 stale_inference -> stale, 409 heatmap_unavailable -> ready, heatmap unavailable). */
  summaryError: Error | null;
  card: ModelCardView | null;
  cardError: Error | null;
  texts: SafetyTextsPayload | null;
  textsError: Error | null;
}

function isApiError(error: Error | null, code: string, status: number): boolean {
  return error instanceof ApiError && error.code === code && error.status === status;
}

/** A 409 `stale_inference` from the screening or summary request means the result no longer matches the slide (D-36). */
function isStaleInference(error: Error | null): boolean {
  return isApiError(error, "stale_inference", 409);
}

/** The progress label of an inference job, for `{step}` in "Prediction running · {step}". */
export function jobStepLabel(job: JobInfo): string {
  const parts: string[] = [];
  if (job.stage) {
    parts.push(job.stage);
  }
  const total = job.progress_total ?? 0;
  if (total > 0) {
    parts.push(`${job.progress_done ?? 0}/${total}`);
  }
  return parts.length > 0 ? parts.join(" ") : job.status;
}

function deriveCardStatus(selection: AnalysisSelection, card: ModelCardView | null, cardError: Error | null): CardStatus {
  if (!selection.model) {
    return "missing";
  }
  if (cardError) {
    // 404 = no card registered; any other failure (409 model_card_invalid, 5xx, network) means the card cannot be trusted.
    return cardError instanceof ApiError && cardError.status === 404 ? "missing" : "invalid";
  }
  return card ? "ok" : "loading";
}

function row(
  state: ScreeningStateName,
  reasonKey: MessageKey | null,
  cardStatus: CardStatus,
  extra: Partial<Pick<ScreeningView, "extractFirst" | "step">> = {},
): ScreeningView {
  return {
    state,
    synthetic: false,
    heatmap: "hidden",
    cardStatus,
    reasonKey,
    heatmapReason: null,
    extractFirst: extra.extractFirst ?? false,
    step: extra.step ?? null,
  };
}

/** Map the selection and the request outcomes onto one D-36 row. See `SCREENING_STATE_PRECEDENCE` for the order. */
export function deriveScreeningState(input: ScreeningStateInput): ScreeningView {
  const { selection, screening, screeningError, summaryError, card, cardError, texts, textsError } = input;
  const cardStatus = deriveCardStatus(selection, card, cardError);
  const status = selection.status;

  // 1. Without the safety texts nothing the model produced may be shown (the banner and About data stay, D-36).
  if (textsError) {
    return row("texts_unavailable", "screening.texts_unavailable", cardStatus);
  }
  // 2.
  if (selection.slideId === null) {
    return row("no_slide", "screening.select_slide", cardStatus);
  }
  // 3. Texts still in flight (first load or a language switch), a failed status load, or no status yet.
  if (!texts) {
    return row("loading", "screening.loading", cardStatus);
  }
  if (selection.loadError) {
    return row("load_error", "screening.load_error", cardStatus);
  }
  if (!status) {
    return row("loading", "screening.loading", cardStatus);
  }

  const extractions = status.patch_extractions;
  const hasReadyExtraction = extractions.some((e) => e.status === "ready");
  const hasStaleExtraction = extractions.some((e) => e.status === "stale");

  // 4. The slide file changed after the patches (or the backend says the result is stale).
  if ((!hasReadyExtraction && hasStaleExtraction) || isStaleInference(screeningError) || isStaleInference(summaryError)) {
    return row("stale", "screening.stale", cardStatus);
  }
  // 5. No usable patch data. On a slide with neither patches nor models this wins over `no_model` (backend A).
  if (!hasReadyExtraction) {
    return row("no_patch_data", "screening.no_patch_data", cardStatus);
  }
  // 6.
  if (!selection.model) {
    return row("no_model", "screening.no_model", cardStatus);
  }
  // 7.
  const job = selection.activeInferenceJob;
  if (job) {
    return row(
      "inference_running",
      job.status === "queued" ? "screening.inference_queued" : "screening.inference_running",
      cardStatus,
      { step: jobStepLabel(job) },
    );
  }
  // 8.
  const result = selection.result;
  if (!result) {
    return row("no_inference", "screening.no_inference", cardStatus, { extractFirst: !selection.featureCacheReady });
  }
  // 9. Any screening failure that is not a stale 409.
  if (screeningError) {
    return row("screening_error", "screening.error", cardStatus);
  }
  // A result exists but its screening response has not arrived (or still belongs to another inference): no output yet.
  if (!screening || screening.inference_id !== result.inference_id) {
    return row("loading", "screening.loading", cardStatus);
  }

  // 10. Ready: a fresh completed inference with its screening payload. Heatmap and card are orthogonal attributes.
  let heatmap: HeatmapAvailability = "shown";
  let heatmapReason: string | null = null;
  if (summaryError) {
    heatmap = "unavailable";
    heatmapReason = isApiError(summaryError, "heatmap_unavailable", 409)
      ? summaryError.message
      : summaryError instanceof ApiError
        ? summaryError.code
        : "attention_unavailable";
  } else if (!screening.heatmap.available) {
    heatmap = "unavailable";
    heatmapReason = screening.heatmap.reason;
  }
  return {
    state: "ready",
    synthetic: screening.synthetic === true,
    heatmap,
    cardStatus,
    reasonKey: null,
    heatmapReason,
    extractFirst: false,
    step: null,
  };
}
