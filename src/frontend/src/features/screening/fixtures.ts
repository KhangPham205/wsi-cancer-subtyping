/**
 * Typed Screening fixtures for tests (never imported by production code).
 *
 * The safety texts are built from the backend YAML through a raw import (it is JSON-compatible, a backend test pins that), so no
 * wording is copied into the frontend. The TCGA acknowledgement and citation strings are About-data constants and never appear
 * here. The disclaimer is the exact pipeline `DISCLAIMER`, which the YAML lists as an allowed data term.
 */

import safetyTextsRaw from "../../../../ai/wsi_ai/generation/texts/safety_texts.v0.yaml?raw";
import type { Lang } from "../../i18n/format";
import { ApiError } from "../../services/api";
import type {
  AnalysisStatusResponse,
  AttentionSummary,
  InferenceResult,
  JobInfo,
  ModelCardView,
  ModelInfo,
  PatchExtractionSummary,
  PatchRankEntry,
  SafetyTextsPayload,
  ScreeningResponse,
} from "../../services/api";
import { DEFAULT_HEATMAP_STATE } from "./useHeatmap";
import type { HeatmapController } from "./useHeatmap";
import { deriveScreeningState } from "./screeningState";
import type { AnalysisSelection, ScreeningStateInput, ScreeningStateName, ScreeningView } from "./screeningState";

export const INFERENCE_ID = "inf_0123456789abcdef";

/** The exact pipeline disclaimer (`wsi_ai.inference.pipeline.DISCLAIMER`); EN data, rendered with lang="en". */
export const PIPELINE_DISCLAIMER =
  "Research software output from a machine-learning model. Not a clinical diagnosis; attention values are not validated explanations.";

/** The Phase-7-shaped calibration qualification sentence (`calibration_qualification`), EN data. */
export const CALIBRATION_QUALIFICATION =
  "Temperature scaling was fitted on pooled out-of-fold logits of the cross-validation fold models. " +
  "Cross-fitted on those predictions it changed Brier 0.250 before and 0.230 after, ECE (5 equal-mass bins) 0.120 before and 0.060 after, NLL 0.700 before and 0.640 after (lower is better). " +
  "The temperature is applied to a different (refit) model, so it is an approximation, not a measured property of the registered model.";

interface SafetyYaml {
  texts: Record<string, Record<Lang, string>>;
}

const SAFETY_YAML = JSON.parse(safetyTextsRaw) as SafetyYaml;

/** The backend safety texts for one language: `texts` is the flat key map the API serves; every VI key is unverified (D-44). */
export function safetyTextsFor(lang: Lang): SafetyTextsPayload {
  const texts: Record<string, string> = {};
  for (const [key, perLang] of Object.entries(SAFETY_YAML.texts)) {
    texts[key] = perLang[lang];
  }
  return { lang, texts, unverified_keys: lang === "vi" ? Object.keys(texts) : [] };
}

/** The language's conjunction for the class list; the VI one is unverified. */
function conjunction(lang: Lang): string {
  return lang === "vi" ? " và " : " and ";
}

function joinClasses(names: string[], lang: Lang): string {
  if (names.length <= 1) {
    return names.join("");
  }
  return `${names.slice(0, -1).join(", ")}${conjunction(lang)}${names[names.length - 1]}`;
}

const DISPLAY_NAMES: Record<Lang, Record<string, string>> = {
  en: { LUAD: "Lung adenocarcinoma (LUAD)", LUSC: "Lung squamous cell carcinoma (LUSC)" },
  vi: { LUAD: "Ung thư biểu mô tuyến phổi (LUAD)", LUSC: "Ung thư biểu mô tế bào vảy phổi (LUSC)" },
};

/** The `scope_note` safety text for `classNames`, exactly as the backend renders it into `scope_text`. */
export function scopeTextFor(lang: Lang, classNames: string[], displayNames: Record<string, string>): string {
  const template = safetyTextsFor(lang).texts.scope_note;
  const list = joinClasses(
    classNames.map((name) => displayNames[name] ?? name),
    lang,
  );
  return template.replace("{class_list}", list);
}

export interface ScreeningOptions {
  lang?: Lang;
  /** Default 0.874 for LUAD / 0.126 for LUSC. */
  confidence?: Record<string, number>;
  predictedClass?: string;
  classNames?: string[];
  displayNames?: Record<string, string>;
  synthetic?: boolean;
}

function baseScreening(opts: ScreeningOptions): ScreeningResponse {
  const lang = opts.lang ?? "en";
  const classNames = opts.classNames ?? ["LUAD", "LUSC"];
  const displayNames = opts.displayNames ?? DISPLAY_NAMES[lang];
  const confidence = opts.confidence ?? { LUAD: 0.874, LUSC: 0.126 };
  const predicted = opts.predictedClass ?? "LUAD";
  const synthetic = opts.synthetic ?? true;
  return {
    schema_version: "screening/1",
    inference_id: INFERENCE_ID,
    slide_id: "slide_a",
    model_id: "model_v0",
    language: lang,
    synthetic,
    honesty_level: synthetic ? "SYNTHETIC-TESTED" : "TRAINED-ON-REAL",
    prediction: {
      predicted_class: predicted,
      class_names: classNames,
      class_display_names: Object.fromEntries(classNames.map((name) => [name, displayNames[name] ?? name])),
      class_display_unverified: lang === "vi",
      confidence,
      predicted_confidence: confidence[predicted] ?? 0,
      confidence_kind: "uncalibrated",
      raw_probabilities: null,
      calibration: null,
      band: null,
    },
    scope_text: scopeTextFor(lang, classNames, displayNames),
    scope_source: "safety_texts:scope_note",
    texts_version: "texts-0.1.0",
    texts_sha256: "0".repeat(64),
    model_card: {
      available: true,
      reason: null,
      summary: {
        model_version: "v0",
        architecture_description: "Attention-based multiple-instance learning",
        encoders: [{ encoder_id: "resnet50_trunc_imagenet", license: "BSD-3-Clause", note: null }],
        held_out_test_text: "Held-out test: not yet evaluated",
        cv_roc_auc: { mean: 0.739, ci95: [0.624, 0.855], label: "model-selection estimate" },
        calibration_method: null,
      },
    },
    heatmap: { available: true, reason: null, has_class_contribution: false, layers: ["attention"], patch_count: 40 },
    pipeline_version: "1.1.0",
    disclaimer: PIPELINE_DISCLAIMER,
  };
}

/** screening/1 of a synthetic (test-mode) inference with the uncalibrated softmax 0.874 / 0.126. */
export function syntheticScreening(options: ScreeningOptions = {}): ScreeningResponse {
  return baseScreening({ ...options, synthetic: options.synthetic ?? true });
}

/** screening/1 of a real-trained model with the uncalibrated softmax (not evaluated on held-out data). */
export function realScreening(options: ScreeningOptions = {}): ScreeningResponse {
  return baseScreening({ ...options, synthetic: false });
}

/** screening/1 of a temperature-calibrated result (T = 1.3) with the raw softmax kept for the details block. */
export function calibratedScreening(options: ScreeningOptions = {}): ScreeningResponse {
  const response = baseScreening({ ...options, synthetic: options.synthetic ?? false });
  const raw = { LUAD: 0.93, LUSC: 0.07 };
  return {
    ...response,
    prediction: {
      ...response.prediction,
      confidence_kind: "calibrated",
      raw_probabilities: raw,
      calibration: { method: "temperature", temperature: 1.3, source: "checkpoint" },
    },
    model_card: {
      ...response.model_card,
      summary: response.model_card.summary
        ? { ...response.model_card.summary, calibration_method: "temperature" }
        : null,
    },
  };
}

/** A `model-card-view/1` projected from the real V0 card shape (research F3): dict n_patients, null n_slides, a qualification. */
export function v0CardView(overrides: Partial<ModelCardView> = {}): ModelCardView {
  return {
    schema_version: "model-card-view/1",
    model_id: "model_v0",
    model_version: "v0",
    created_at: "2026-10-01T00:00:00Z",
    weights_sha256_prefix: "0123456789ab",
    variant: "V0",
    architecture: { name: "abmil", description: "Attention-based multiple-instance learning" },
    encoders: [
      {
        encoder_id: "resnet50_trunc_imagenet",
        encoder_version: "1.0.0",
        license: "BSD-3-Clause",
        category: "imagenet",
        note: null,
      },
    ],
    task: {
      task_id: "nsclc_subtype",
      task_name: "NSCLC subtype",
      class_names: ["LUAD", "LUSC"],
      class_display_names: {
        LUAD: { en: DISPLAY_NAMES.en.LUAD, vi: DISPLAY_NAMES.vi.LUAD },
        LUSC: { en: DISPLAY_NAMES.en.LUSC, vi: DISPLAY_NAMES.vi.LUSC },
      },
      vi_status: "UNVERIFIED",
      // Deliberately different from the safety-text scope: it must never be rendered as the scope (D-23).
      scope_statement: {
        en: "CARD-ONLY scope statement: H&E diagnostic slides of one cohort.",
        vi: "CARD-ONLY tuyên bố phạm vi.",
      },
    },
    training_data: {
      dataset: "TCGA-NSCLC",
      source: "GDC",
      gdc_data_release: "Data Release 41.0",
      label_source: "Project-level diagnosis label of the cohort",
      n_patients: { LUAD: 60, LUSC: 60 },
      n_slides: null,
      n_institutions: 20,
    },
    protocol: null,
    metrics: {
      cv: null,
      held_out_test: { status: "not_yet_evaluated", text: "Held-out test: not yet evaluated", test_access_count: 0 },
    },
    cv_estimate: { metric: "roc_auc", mean: 0.739, ci95: [0.624, 0.855], label: "model-selection estimate" },
    calibration: { method: "temperature", temperature: 1.3, qualification: CALIBRATION_QUALIFICATION },
    bias_checks: null,
    honesty_level: "TRAINED-ON-REAL",
    honesty_note: null,
    limitations: ["Single cohort."],
    provenance: { git_commit: null, git_dirty: null, cv_run_id: null, refit_run_id: null, task_config_sha256: null },
    ...overrides,
  };
}

/**
 * A card whose held-out test has been evaluated (Phase 16 shape): two metrics with a 95 % CI, one without (skipped by the
 * generic table), a status string and a note.
 */
export function evaluatedCardView(overrides: Partial<ModelCardView> = {}): ModelCardView {
  const base = v0CardView();
  return {
    ...base,
    metrics: {
      cv: null,
      held_out_test: {
        status: "evaluated",
        text: "Held-out test: evaluated once on 30 patients",
        test_access_count: 1,
        roc_auc: { value: 0.812, ci95: [0.703, 0.9] },
        balanced_accuracy: { value: 0.745, ci95: [0.6, 0.85] },
        sensitivity: { value: 0.7 },
        note: "x",
      },
    },
    ...overrides,
  };
}

/** A fusion-model card: a CC-BY-NC encoder next to an MIT one (D-38, the non-commercial licence propagates). */
export function ncEncoderCardView(overrides: Partial<ModelCardView> = {}): ModelCardView {
  return v0CardView({
    model_id: "model_v4",
    model_version: "v4",
    variant: "V4",
    encoders: [
      {
        encoder_id: "convnextv2_tiny_in22k_imagenet",
        encoder_version: "1.0.0",
        license: "CC-BY-NC-4.0",
        category: "imagenet",
        note: null,
      },
      { encoder_id: "swin_tiny_in22k_imagenet", encoder_version: "1.0.0", license: "MIT", category: "imagenet", note: null },
    ],
    ...overrides,
  });
}

// ---- selections and full state inputs, one per D-36 row --------------------------------------------------------------

const readyExtraction: PatchExtractionSummary = {
  extraction_id: "ext_0123456789abcdef",
  status: "ready",
  patch_count: 40,
  extraction_config: {},
  native_level: 0,
  native_level_downsample: 1,
};
const staleExtraction: PatchExtractionSummary = { ...readyExtraction, extraction_id: "ext_1111111111111111", status: "stale" };

export const MODEL_UNAVAILABLE_MESSAGE = "Model unavailable — training/checkpoint required.";

export const modelInfo: ModelInfo = {
  model_id: "model_v0",
  status: "available",
  class_names: ["LUAD", "LUSC"],
  encoder_id: "resnet50_trunc_imagenet",
  provenance: "trained",
};

const inferenceResult: InferenceResult = {
  inference_id: INFERENCE_ID,
  status: "completed",
  slide_id: "slide_a",
  slide_version: "v1",
  extraction_id: readyExtraction.extraction_id,
  task_id: "nsclc_subtype",
  task_name: "NSCLC subtype",
  model_id: modelInfo.model_id,
  model_version: "v0",
  model_architecture: "abmil",
  model_provenance: "trained",
  encoder_id: "resnet50_trunc_imagenet",
  encoder_version: "1.0.0",
  feature_cache_id: "feat_0123456789abcdef",
  feature_cache_hit: true,
  class_names: ["LUAD", "LUSC"],
  predicted_class: "LUAD",
  predicted_index: 0,
  class_probabilities: { LUAD: 0.874, LUSC: 0.126 },
  patch_count: 40,
  attention_available: true,
  device: {},
  runtime: {},
  pipeline_version: "1.1.0",
  disclaimer: PIPELINE_DISCLAIMER,
  created_at: "2026-10-01T00:00:00Z",
};

export function runningJob(overrides: Partial<JobInfo> = {}): JobInfo {
  return {
    job_id: "job_0000000000000001",
    job_type: "inference",
    slide_id: "slide_a",
    status: "running",
    stage: "attention",
    progress_done: 10,
    progress_total: 40,
    created_at: "2026-10-01T00:00:00Z",
    updated_at: "2026-10-01T00:00:01Z",
    ...overrides,
  };
}

export function analysisStatus(overrides: Partial<AnalysisStatusResponse> = {}): AnalysisStatusResponse {
  return {
    slide_id: "slide_a",
    patch_extractions: [readyExtraction],
    feature_caches: [],
    encoders: [],
    models: [modelInfo],
    active_jobs: [],
    recent_jobs: [],
    inference_results: [inferenceResult],
    model_unavailable_message: MODEL_UNAVAILABLE_MESSAGE,
    ...overrides,
  };
}

/** The AnalysisPanel selection that, together with `screeningInputFor`, derives the D-36 row `state`. */
export function selectionFor(state: ScreeningStateName): AnalysisSelection {
  const ready: AnalysisSelection = {
    slideId: "slide_a",
    status: analysisStatus(),
    loadError: null,
    extraction: readyExtraction,
    model: modelInfo,
    result: inferenceResult,
    activeInferenceJob: null,
    featureCacheReady: true,
  };
  switch (state) {
    case "no_slide":
      return { ...ready, slideId: null, status: null, extraction: null, model: null, result: null };
    case "loading":
      return { ...ready, status: null };
    case "load_error":
      return { ...ready, status: null, loadError: "http_error" };
    case "stale":
      return {
        ...ready,
        status: analysisStatus({ patch_extractions: [staleExtraction] }),
        extraction: null,
        result: null,
      };
    case "no_patch_data":
      return { ...ready, status: analysisStatus({ patch_extractions: [] }), extraction: null, result: null };
    case "no_model":
      return { ...ready, status: analysisStatus({ models: [] }), model: null, result: null };
    case "inference_running":
      return { ...ready, result: null, activeInferenceJob: runningJob() };
    case "no_inference":
      return { ...ready, result: null, featureCacheReady: false };
    default:
      return ready;
  }
}

/** A complete `deriveScreeningState` input for `state`; `overrides` replace any field (for example the screening response). */
export function screeningInputFor(
  state: ScreeningStateName,
  overrides: Partial<ScreeningStateInput> = {},
  lang: Lang = "en",
): ScreeningStateInput {
  const base: ScreeningStateInput = {
    selection: selectionFor(state),
    screening: syntheticScreening({ lang }),
    screeningError: null,
    summaryError: null,
    card: v0CardView(),
    cardError: null,
    texts: safetyTextsFor(lang),
    textsError: null,
  };
  switch (state) {
    case "texts_unavailable":
      return { ...base, texts: null, textsError: new ApiError("down", "http_error", 500), screening: null, ...overrides };
    case "loading":
      return { ...base, screening: null, ...overrides };
    case "screening_error":
      return { ...base, screening: null, screeningError: new ApiError("down", "http_error", 500), ...overrides };
    case "ready":
      return { ...base, ...overrides };
    default:
      return { ...base, screening: null, ...overrides };
  }
}

/** The honest view for `state`, derived by the real state machine so the row and its inputs can never disagree. */
export function viewFor(
  state: ScreeningStateName,
  overrides: Partial<ScreeningStateInput> = {},
  lang: Lang = "en",
): { view: ScreeningView; input: ScreeningStateInput } {
  const input = screeningInputFor(state, overrides, lang);
  const view = deriveScreeningState(input);
  if (view.state !== state) {
    throw new Error(`fixture for "${state}" derived "${view.state}"`);
  }
  return { view, input };
}

// ---- attention summary and heatmap controller stand-ins (HeatmapControls, TopPatchGallery, OverviewThumbs) -------------

/** The nine viridis stops the backend serves (`legend("viridis")`, D-06). */
export const VIRIDIS_STOPS = [
  "#440154",
  "#472d7b",
  "#3b528b",
  "#2c728e",
  "#21918c",
  "#28ae80",
  "#5ec962",
  "#addc30",
  "#fde725",
];

/** The nine PuOr stops the backend serves (`legend("puor")`, D-06). */
export const PUOR_STOPS = [
  "#7f3b08",
  "#b35806",
  "#e08214",
  "#fdb863",
  "#f7f7f7",
  "#b2abd2",
  "#8073ac",
  "#542788",
  "#2d004b",
];

export interface AttentionSummaryOptions {
  /** Patch count N (default 40). */
  n?: number;
  /** Length of `top_k` (default min(8, N)) and of `bottom_k` (default min(4, N)). */
  k?: number;
  bottom?: number;
  /** Adds the per-class contribution layers and `contribution_top` (4 patches per class). */
  contribution?: boolean;
  classNames?: string[];
  nearUniform?: boolean;
  inferenceId?: string;
}

function rankEntry(rank: number, n: number, patchIndex: number): PatchRankEntry {
  return {
    rank,
    patch_index: patchIndex,
    patch_id: `p${patchIndex}`,
    x_level0: 1000 + patchIndex * 256,
    y_level0: 2000 + patchIndex * 128,
    width_level0: 256,
    height_level0: 256,
    attention: Math.max(0.001, 0.2 - rank * 0.004),
    rank_pct: (100 * rank) / n,
  };
}

/** An `attention-summary/1` for N patches (rank r is patch_index r - 1; `bottom_k` is lowest attention first, as the backend orders it). */
export function attentionSummaryFor(options: AttentionSummaryOptions = {}): AttentionSummary {
  const n = options.n ?? 40;
  const k = Math.min(options.k ?? 8, n);
  const bottom = Math.min(options.bottom ?? 4, n);
  const classNames = options.classNames ?? ["LUAD", "LUSC"];
  const contribution = options.contribution ?? false;
  const topK = Array.from({ length: k }, (_, i) => rankEntry(i + 1, n, i));
  const bottomK = Array.from({ length: bottom }, (_, i) => rankEntry(n - i, n, n - i - 1));
  return {
    schema_version: "attention-summary/1",
    inference_id: options.inferenceId ?? INFERENCE_ID,
    slide_id: "slide_a",
    pipeline_version: "1.1.0",
    patch_count: n,
    grid: {
      origin_x: 0,
      origin_y: 0,
      cell_w: 256,
      cell_h: 256,
      cols: 8,
      rows: 8,
      level0_width: 2048,
      level0_height: 2048,
      footprint_w: 256,
      footprint_h: 256,
      overlap: false,
    },
    layers: contribution ? ["attention", ...classNames.map((name) => `contribution:${name}`)] : ["attention"],
    has_class_contribution: contribution,
    stats: {
      n,
      effective_patches: Math.min(n, 18.4),
      effective_fraction: Math.min(1, 18.4 / n),
      top10_mass: 0.412,
      max_attention: 0.2,
      uniform_attention: 1 / n,
      near_uniform: options.nearUniform ?? false,
    },
    top_k: topK,
    bottom_k: bottomK,
    contribution_top: contribution
      ? Object.fromEntries(
          classNames.map((name, c) => [
            name,
            Array.from({ length: Math.min(4, n) }, (_, i) => rankEntry(i + 1, n, (i + 1 + c * 10) % n)),
          ]),
        )
      : null,
    legend: {
      attention: { cmap: "viridis", stops: VIRIDIS_STOPS, norm: "rank" },
      contribution: contribution ? { cmap: "puor", stops: PUOR_STOPS, norm: "symmetric_linear" } : null,
    },
    renderer_version: "1",
    synthetic: true,
  } as AttentionSummary;
}

/** A `HeatmapController` with no-op setters; pass `vi.fn()` setters (and `state` fields, merged over the defaults) as overrides. */
export function heatmapStub(
  overrides: Partial<Omit<HeatmapController, "state">> & { state?: Partial<HeatmapController["state"]> } = {},
): HeatmapController {
  const noop = () => undefined;
  const { state, ...rest } = overrides;
  return {
    state: { ...DEFAULT_HEATMAP_STATE, ...state },
    setEnabled: noop,
    setLayer: noop,
    setNorm: noop,
    setTopPct: noop,
    setOpacity: noop,
    setShowOutlines: noop,
    setFocused: noop,
    image: null,
    imageStatus: "idle",
    tooltip: () => null,
    highlights: [],
    ...rest,
  };
}
