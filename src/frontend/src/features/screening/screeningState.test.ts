import { describe, expect, it } from "vitest";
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
import { SCREENING_STATE_PRECEDENCE, deriveScreeningState } from "./screeningState";
import type { AnalysisSelection, ScreeningStateInput, ScreeningView } from "./screeningState";

// ---- fixtures (typed, no network) --------------------------------------------------------------

const INFERENCE_ID = "inf_0123456789abcdef";

const readyExtraction: PatchExtractionSummary = {
  extraction_id: "ext_0123456789abcdef",
  status: "ready",
  patch_count: 40,
  extraction_config: {},
  native_level: 0,
  native_level_downsample: 1,
};
const staleExtraction: PatchExtractionSummary = { ...readyExtraction, extraction_id: "ext_1111111111111111", status: "stale" };

const model: ModelInfo = {
  model_id: "model_v0",
  status: "available",
  class_names: ["LUAD", "LUSC"],
  encoder_id: "resnet50_trunc_imagenet",
  provenance: "trained",
};

const result: InferenceResult = {
  inference_id: INFERENCE_ID,
  status: "completed",
  slide_id: "slide_a",
  slide_version: "v1",
  extraction_id: readyExtraction.extraction_id,
  task_id: "nsclc",
  task_name: "NSCLC subtype",
  model_id: model.model_id,
  model_version: "1",
  model_architecture: "abmil",
  model_provenance: "trained",
  encoder_id: "resnet50_trunc_imagenet",
  encoder_version: "1.0.0",
  feature_cache_id: "feat_0123456789abcdef",
  feature_cache_hit: true,
  class_names: ["LUAD", "LUSC"],
  predicted_class: "LUAD",
  predicted_index: 0,
  class_probabilities: { LUAD: 0.7, LUSC: 0.3 },
  patch_count: 40,
  attention_available: true,
  device: {},
  runtime: {},
  pipeline_version: "1.1.0",
  disclaimer: "Research prototype.",
  created_at: "2026-01-01T00:00:00Z",
};

function job(overrides: Partial<JobInfo> = {}): JobInfo {
  return {
    job_id: "job_0000000000000001",
    job_type: "inference",
    slide_id: "slide_a",
    status: "running",
    stage: "attention",
    progress_done: 10,
    progress_total: 40,
    created_at: "2026-01-01T00:00:00Z",
    updated_at: "2026-01-01T00:00:01Z",
    ...overrides,
  };
}

function status(overrides: Partial<AnalysisStatusResponse> = {}): AnalysisStatusResponse {
  return {
    slide_id: "slide_a",
    patch_extractions: [readyExtraction],
    feature_caches: [],
    encoders: [],
    models: [model],
    active_jobs: [],
    recent_jobs: [],
    inference_results: [result],
    model_unavailable_message: "Model unavailable — training/checkpoint required.",
    ...overrides,
  };
}

/** A selection for a slide with a ready extraction, an available model and a completed result. */
function selection(overrides: Partial<AnalysisSelection> = {}): AnalysisSelection {
  return {
    slideId: "slide_a",
    status: status(),
    loadError: null,
    extraction: readyExtraction,
    model,
    result,
    activeInferenceJob: null,
    featureCacheReady: true,
    ...overrides,
  };
}

const texts: SafetyTextsPayload = { lang: "en", texts: { banner: "Research prototype." }, unverified_keys: [] };

function screeningResponse(overrides: Partial<ScreeningResponse> = {}): ScreeningResponse {
  return {
    schema_version: "screening/1",
    inference_id: INFERENCE_ID,
    slide_id: "slide_a",
    model_id: model.model_id,
    language: "en",
    synthetic: true,
    honesty_level: "SYNTHETIC-TESTED",
    prediction: {
      predicted_class: "LUAD",
      class_names: ["LUAD", "LUSC"],
      class_display_names: { LUAD: "Adenocarcinoma", LUSC: "Squamous cell carcinoma" },
      class_display_unverified: false,
      confidence: { LUAD: 0.7, LUSC: 0.3 },
      predicted_confidence: 0.7,
      confidence_kind: "uncalibrated",
      raw_probabilities: null,
      calibration: null,
      band: null,
    },
    scope_text: "scope",
    scope_source: "safety_texts",
    texts_version: "v0",
    texts_sha256: "0".repeat(8),
    model_card: { available: true, reason: null, summary: null },
    heatmap: { available: true, reason: null, has_class_contribution: false, layers: ["attention"], patch_count: 40 },
    pipeline_version: "1.1.0",
    disclaimer: "Research prototype.",
    ...overrides,
  };
}

const card = { schema_version: "model-card-view/1", model_id: model.model_id } as ModelCardView;

/** The all-green input: every request answered, a synthetic result, card present. */
function input(overrides: Partial<ScreeningStateInput> = {}): ScreeningStateInput {
  return {
    selection: selection(),
    screening: screeningResponse(),
    screeningError: null,
    summaryError: null,
    card,
    cardError: null,
    texts,
    textsError: null,
    ...overrides,
  };
}

function derive(overrides: Partial<ScreeningStateInput> = {}): ScreeningView {
  return deriveScreeningState(input(overrides));
}

const stale409 = new ApiError("stale", "stale_inference", 409);

// ---- tracer ------------------------------------------------------------------------------------

describe("deriveScreeningState tracer", () => {
  it("ready synthetic row", () => {
    const view = derive();
    expect(view.state).toBe("ready");
    expect(view.synthetic).toBe(true);
    expect(view.heatmap).toBe("shown");
    expect(view.cardStatus).toBe("ok");
    expect(view.reasonKey).toBeNull();
  });

  it("409 stale_inference from screening maps to stale", () => {
    const view = derive({ screening: null, screeningError: stale409 });
    expect(view.state).toBe("stale");
    expect(view.reasonKey).toBe("screening.stale");
    expect(view.heatmap).toBe("hidden");
    expect(view.synthetic).toBe(false);
  });

  it("precedence order", () => {
    expect(SCREENING_STATE_PRECEDENCE).toEqual([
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
    ]);

    /**
     * An input in which every condition from `SCREENING_STATE_PRECEDENCE[from]` onwards holds (as far as they can hold together):
     * the first row of that suffix must win, so removing the conditions one by one walks the whole list in order.
     */
    function holding(from: number): ScreeningStateInput {
      const active = new Set(SCREENING_STATE_PRECEDENCE.slice(from));
      const sel = selection();
      let screeningError: Error | null = null;
      if (active.has("stale")) {
        sel.status = status({ patch_extractions: [staleExtraction] });
      } else if (active.has("no_patch_data")) {
        sel.status = status({ patch_extractions: [] });
      }
      if (active.has("no_model")) sel.model = null;
      if (active.has("inference_running")) sel.activeInferenceJob = job();
      if (active.has("no_inference")) sel.result = null;
      if (active.has("screening_error")) screeningError = new ApiError("boom", "internal_error", 500);
      if (active.has("load_error")) sel.loadError = "boom";
      if (active.has("no_slide")) sel.slideId = null;
      return {
        selection: sel,
        screening: active.has("screening_error") || !sel.result ? null : screeningResponse(),
        screeningError,
        summaryError: null,
        card,
        cardError: null,
        texts: active.has("texts_unavailable") || active.has("loading") ? null : texts,
        textsError: active.has("texts_unavailable") ? new Error("texts") : null,
      };
    }

    SCREENING_STATE_PRECEDENCE.forEach((name, index) => {
      expect(deriveScreeningState(holding(index)).state, `suffix from ${name}`).toBe(name);
    });
  });
});
