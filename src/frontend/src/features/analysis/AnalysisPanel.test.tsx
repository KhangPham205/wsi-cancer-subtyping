import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { AnalysisPanel, PHASE7_UI_STRINGS, PHASE9_UI_STRINGS, PHASE20D05_UI_STRINGS } from "./AnalysisPanel";
import { en, I18nProvider, LANG_STORAGE_KEY } from "../../i18n";
import type { Lang } from "../../i18n";
import { modelConfidence } from "../../services/api";
import type { AnalysisStatusResponse, InferenceResult, JobInfo, ModelInfo } from "../../services/api";

const MODEL_UNAVAILABLE = "Model unavailable — training/checkpoint required.";

const encoder = {
  encoder_id: "resnet50_trunc_imagenet",
  encoder_version: "1.0.0",
  display_name: "ResNet-50 (ImageNet-1K V1) truncated after layer3",
  category: "ImageNet-pretrained engineering baseline",
  pretraining_domain: "natural_images",
  embedding_dim: 1024,
  license: "BSD-3-Clause",
  source: "torchvision",
  available: true,
  unavailable_reason: null,
};

const extraction = {
  extraction_id: "ext_0123456789abcdef",
  status: "ready" as const,
  patch_count: 40,
  extraction_config: { output_width: 256, output_height: 256, resolution_mode: "native_level" },
  native_level: 0,
  native_level_downsample: 1,
};

function status(overrides: Partial<AnalysisStatusResponse> = {}): AnalysisStatusResponse {
  return {
    slide_id: "slide_a",
    patch_extractions: [extraction],
    feature_caches: [],
    encoders: [encoder],
    models: [],
    active_jobs: [],
    recent_jobs: [],
    inference_results: [],
    model_unavailable_message: MODEL_UNAVAILABLE,
    ...overrides,
  };
}

function job(overrides: Partial<JobInfo>): JobInfo {
  return {
    job_id: "job_0000000000000001",
    job_type: "feature_extraction",
    slide_id: "slide_a",
    status: "running",
    stage: "feature_extraction",
    progress_done: 10,
    progress_total: 40,
    created_at: "2026-01-01T00:00:00Z",
    updated_at: "2026-01-01T00:00:01Z",
    ...overrides,
  };
}

const SCOPE_STATEMENT =
  "This model only distinguishes LUAD from LUSC on H&E diagnostic slides. It will output one of these two for " +
  "any slide, including normal lung, other tumour types, metastases or non-lung tissue.";
const FORBIDDEN_WORDING = /severity|diagnos|detect/i;

const RESULT_DISCLAIMER = "Research software output. Not a clinical diagnosis.";

function makeResult(overrides: Partial<InferenceResult> = {}): InferenceResult {
  return {
    inference_id: "inf_1", status: "completed", slide_id: "slide_a", slide_version: "1:1:1",
    extraction_id: extraction.extraction_id, task_id: "task_x", task_name: "Task X",
    model_id: "model_x", model_version: "1.0.0", model_architecture: "abmil",
    model_provenance: "trained_on_labeled_data", encoder_id: encoder.encoder_id, encoder_version: "1.0.0",
    encoder_category: encoder.category, feature_cache_id: "feat_1", feature_cache_hit: true,
    class_names: ["alpha", "beta"], predicted_class: "beta", predicted_index: 1,
    class_probabilities: { alpha: 0.25, beta: 0.75 },
    class_probabilities_display: { alpha: "25.0%", beta: "75.0%" },
    patch_count: 40, attention_available: true,
    device: { device: "cuda:0", name: "GPU" }, runtime: { total_seconds: 1.5 }, pipeline_version: "1.0.0",
    disclaimer: RESULT_DISCLAIMER, created_at: "2026-01-01T00:00:00Z",
    ...overrides,
  };
}

function predictionStatus(result: InferenceResult, model: Partial<ModelInfo> = {}) {
  return status({
    models: [{ model_id: "model_x", status: "available", class_names: ["alpha", "beta"], task_name: "Task X",
               provenance: "trained_on_labeled_data", ...model }],
    feature_caches: [{ feature_id: "feat_1", extraction_id: extraction.extraction_id, patch_count: 40,
                       embedding_dim: 1024, encoder_id: encoder.encoder_id, encoder_version: "1.0.0" }],
    inference_results: [result],
  });
}

function mockFetch(handler: (url: string, init?: RequestInit) => unknown) {
  const fn = vi.fn(async (url: string, init?: RequestInit) => {
    const body = handler(url, init);
    return new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
  });
  vi.stubGlobal("fetch", fn);
  return fn;
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("AnalysisPanel", () => {
  it("shows an honest unavailable state when no model or patch data exists", async () => {
    mockFetch(() => status({ patch_extractions: [] }));
    render(<AnalysisPanel slideId="slide_a" />);
    expect(await screen.findByTestId("analysis-no-patch-data")).toBeInTheDocument();
    expect(screen.getByTestId("analysis-model-unavailable")).toHaveTextContent(MODEL_UNAVAILABLE);
    expect(screen.queryByTestId("analysis-prediction")).not.toBeInTheDocument();
    expect(screen.queryByText(/%$/)).not.toBeInTheDocument(); // no fake probabilities
  });

  it("offers feature extraction when patch data is ready and posts the request", async () => {
    const fetchMock = mockFetch((url) =>
      url.endsWith("/features/extract")
        ? { feature_id: "feat_1", slide_id: "slide_a", extraction_id: extraction.extraction_id,
            encoder_id: encoder.encoder_id, status: "queued", job: job({ status: "queued" }) }
        : status(),
    );
    render(<AnalysisPanel slideId="slide_a" />);
    expect(await screen.findByTestId("analysis-patch-ready")).toHaveTextContent("40 patches");
    expect(screen.getByTestId("analysis-features-missing")).toBeInTheDocument();
    fireEvent.click(screen.getByTestId("analysis-extract-features"));
    await waitFor(() =>
      expect(fetchMock.mock.calls.some(([u, init]) => String(u).endsWith("/features/extract") && init?.method === "POST")).toBe(true),
    );
    const post = fetchMock.mock.calls.find(([u]) => String(u).endsWith("/features/extract"))!;
    expect(JSON.parse(String(post[1]!.body))).toEqual({
      extraction_id: extraction.extraction_id,
      encoder_id: encoder.encoder_id,
    });
  });

  it("requests every encoder the selected model needs", async () => {
    const ids = ["resnet50_trunc_imagenet", "convnextv2_base_imagenet", "swin_tiny_imagenet"];
    const encoders = ids.map((id) => ({ ...encoder, encoder_id: id, display_name: `Encoder ${id}` }));
    const fetchMock = mockFetch((url) =>
      url.endsWith("/features/extract")
        ? { feature_id: "feat_1", slide_id: "slide_a", extraction_id: extraction.extraction_id,
            encoder_id: ids[0], status: "queued", job: job({ status: "queued" }) }
        : status({
            encoders,
            models: [{ model_id: "dual_model", status: "available", class_names: ["alpha", "beta"],
                       encoder_ids: ids, provenance: "trained_on_labeled_data" }],
          }),
    );
    render(<AnalysisPanel slideId="slide_a" />);
    await screen.findByTestId("analysis-patch-ready");
    await waitFor(() => expect(screen.getByTestId("analysis-extract-features")).toBeEnabled());
    fireEvent.click(screen.getByTestId("analysis-extract-features"));
    await waitFor(() => expect(fetchMock.mock.calls.some(([u]) => String(u).endsWith("/features/extract"))).toBe(true));
    const post = fetchMock.mock.calls.find(([u]) => String(u).endsWith("/features/extract"))!;
    expect(JSON.parse(String(post[1]!.body))).toEqual({ extraction_id: extraction.extraction_id, encoder_ids: ids });
  });

  it("shows a non-commercial licence badge for CC-BY-NC encoders", async () => {
    const ids = ["resnet50_trunc_imagenet", "convnextv2_base_imagenet"];
    const convnext = {
      ...encoder, encoder_id: ids[1], display_name: "ConvNeXtV2 Base", library: "timm",
      license_id: "cc-by-nc-4.0", license_requires_acceptance: true, license_accepted: true,
    };
    mockFetch(() =>
      status({
        encoders: [encoder, convnext],
        models: [{ model_id: "dual_model", status: "available", class_names: ["alpha", "beta"], encoder_ids: ids }],
      }),
    );
    render(<AnalysisPanel slideId="slide_a" />);
    expect(await screen.findByTestId("analysis-encoder-row-" + ids[0])).toHaveTextContent("ResNet-50");
    expect(screen.getByTestId("analysis-encoder-row-" + ids[1])).toHaveTextContent("ConvNeXtV2 Base");
    expect(screen.getByTestId("analysis-license-badge-" + ids[1])).toHaveTextContent(
      "Non-commercial licence: CC-BY-NC-4.0",
    );
    expect(screen.queryByTestId("analysis-license-badge-" + ids[0])).not.toBeInTheDocument();
  });

  it("disables extraction and prediction when any required encoder is unavailable", async () => {
    const ids = ["resnet50_trunc_imagenet", "convnextv2_base_imagenet"];
    const convnext = {
      ...encoder, encoder_id: ids[1], display_name: "ConvNeXtV2 Base",
      available: false, unavailable_reason: "Encoder weights are not installed.",
    };
    mockFetch(() =>
      status({
        encoders: [encoder, convnext],
        models: [{ model_id: "dual_model", status: "available", class_names: ["alpha", "beta"], encoder_ids: ids }],
      }),
    );
    render(<AnalysisPanel slideId="slide_a" />);
    expect(await screen.findByTestId("analysis-encoder-unavailable")).toHaveTextContent("not installed");
    expect(screen.getByTestId("analysis-encoder-row-" + ids[0])).toHaveTextContent("not extracted yet");
    expect(screen.getByTestId("analysis-encoder-row-" + ids[1])).toHaveTextContent("unavailable");
    expect(screen.getByTestId("analysis-extract-features")).toBeDisabled();
    expect(screen.getByTestId("analysis-predict")).toBeDisabled();
  });

  it("treats features as ready only when every required cache exists", async () => {
    const ids = ["resnet50_trunc_imagenet", "convnextv2_base_imagenet"];
    const convnext = { ...encoder, encoder_id: ids[1], display_name: "ConvNeXtV2 Base" };
    const cache = (encoder_id: string, feature_id: string) => ({
      feature_id, extraction_id: extraction.extraction_id, patch_count: 40, embedding_dim: 1024,
      encoder_id, encoder_version: "1.0.0",
    });
    const models = [{ model_id: "dual_model", status: "available" as const, class_names: ["alpha", "beta"], encoder_ids: ids }];
    let caches = [cache(ids[0], "feat_a")];
    mockFetch(() => status({ encoders: [encoder, convnext], models, feature_caches: caches }));
    const { unmount } = render(<AnalysisPanel slideId="slide_a" />);
    expect(await screen.findByTestId("analysis-features-missing")).toBeInTheDocument();
    expect(screen.queryByTestId("analysis-features-ready")).not.toBeInTheDocument();
    expect(screen.getByTestId("analysis-encoder-row-" + ids[0])).toHaveTextContent("cached");
    expect(screen.getByTestId("analysis-encoder-row-" + ids[1])).toHaveTextContent("not extracted yet");
    expect(screen.getByTestId("analysis-extract-features")).toBeInTheDocument();
    unmount();

    caches = [cache(ids[0], "feat_a"), cache(ids[1], "feat_b")];
    render(<AnalysisPanel slideId="slide_a" />);
    expect(await screen.findByTestId("analysis-features-ready")).toBeInTheDocument();
    expect(screen.queryByTestId("analysis-features-missing")).not.toBeInTheDocument();
    expect(screen.queryByTestId("analysis-extract-features")).not.toBeInTheDocument();
  });

  it("enables prediction for a multi-encoder model when every encoder's features are ready", async () => {
    const ids = ["resnet50_trunc_imagenet", "swin_tiny_in22k_imagenet"];
    const swin = { ...encoder, encoder_id: ids[1], display_name: "Swin-T" };
    const cache = (encoder_id: string, feature_id: string) => ({
      feature_id, extraction_id: extraction.extraction_id, patch_count: 40, embedding_dim: 1024,
      encoder_id, encoder_version: "1.0.0",
    });
    const models = [{ model_id: "dual_model", status: "available" as const, class_names: ["alpha", "beta"], encoder_ids: ids }];
    const fetchMock = mockFetch((url) =>
      url.endsWith("/predict")
        ? { inference_id: "inf_1", slide_id: "slide_a", model_id: "dual_model", feature_id: "feat_a+feat_b",
            feature_ids: ["feat_a", "feat_b"], status: "queued", job: job({ job_type: "inference", status: "queued" }) }
        : status({ encoders: [encoder, swin], models, feature_caches: [cache(ids[0], "feat_a"), cache(ids[1], "feat_b")] }),
    );
    render(<AnalysisPanel slideId="slide_a" />);
    expect(await screen.findByTestId("analysis-features-ready")).toBeInTheDocument();
    expect(screen.queryByTestId("analysis-multi-encoder-unavailable")).not.toBeInTheDocument();
    expect(screen.getByTestId("analysis-predict")).toBeEnabled();
    fireEvent.click(screen.getByTestId("analysis-predict"));
    await waitFor(() => expect(fetchMock.mock.calls.some(([u]) => String(u).endsWith("/predict"))).toBe(true));
    const post = fetchMock.mock.calls.find(([u]) => String(u).endsWith("/predict"))!;
    expect(JSON.parse(String(post[1]!.body))).toEqual({
      extraction_id: extraction.extraction_id,
      model_id: "dual_model",
    });
  });

  it("keeps prediction enabled for a single-encoder model with its cache", async () => {
    mockFetch(() => predictionStatus(makeResult({ status: "completed" })));
    render(<AnalysisPanel slideId="slide_a" />);
    expect(await screen.findByTestId("analysis-predict")).toBeEnabled();
    expect(screen.queryByTestId("analysis-multi-encoder-unavailable")).not.toBeInTheDocument();
  });

  it("disables extraction when encoder weights are missing", async () => {
    mockFetch(() =>
      status({ encoders: [{ ...encoder, available: false, unavailable_reason: "Encoder weights are not installed." }] }),
    );
    render(<AnalysisPanel slideId="slide_a" />);
    expect(await screen.findByTestId("analysis-encoder-unavailable")).toHaveTextContent("not installed");
    expect(screen.getByTestId("analysis-extract-features")).toBeDisabled();
  });

  it("shows real job progress for a running feature extraction", async () => {
    mockFetch(() => status({ active_jobs: [job({})] }));
    render(<AnalysisPanel slideId="slide_a" />);
    const running = await screen.findByTestId("analysis-feature-running");
    expect(running).toHaveTextContent("10 / 40 patches");
    expect(running).toHaveTextContent("feature_extraction");
  });

  it("renders a completed model-generated prediction", async () => {
    const result: InferenceResult = {
      inference_id: "inf_1", status: "completed", slide_id: "slide_a", slide_version: "1:1:1",
      extraction_id: extraction.extraction_id, task_id: "task_x", task_name: "Task X",
      model_id: "model_x", model_version: "1.0.0", model_architecture: "abmil",
      model_provenance: "trained_on_labeled_data", encoder_id: encoder.encoder_id, encoder_version: "1.0.0",
      encoder_category: encoder.category, feature_cache_id: "feat_1", feature_cache_hit: true,
      class_names: ["alpha", "beta"], predicted_class: "beta", predicted_index: 1,
      class_probabilities: { alpha: 0.25, beta: 0.75 },
      class_probabilities_display: { alpha: "25.0%", beta: "75.0%" },
      patch_count: 40, attention_available: true,
      device: { device: "cuda:0", name: "GPU" }, runtime: { total_seconds: 1.5 }, pipeline_version: "1.0.0",
      disclaimer: "Research software output. Not a clinical diagnosis.", created_at: "2026-01-01T00:00:00Z",
    };
    mockFetch(() =>
      status({
        models: [{ model_id: "model_x", status: "available", class_names: ["alpha", "beta"], task_name: "Task X",
                   provenance: "trained_on_labeled_data" }],
        feature_caches: [{ feature_id: "feat_1", extraction_id: extraction.extraction_id, patch_count: 40,
                           embedding_dim: 1024, encoder_id: encoder.encoder_id, encoder_version: "1.0.0" }],
        inference_results: [result],
      }),
    );
    render(<AnalysisPanel slideId="slide_a" />);
    expect(await screen.findByTestId("analysis-predicted-class")).toHaveTextContent("beta");
    expect(screen.getByText("75.0%")).toBeInTheDocument();
    expect(screen.getByTestId("analysis-features-ready")).toHaveTextContent("40 × 1024");
    expect(screen.getByText(/Not a clinical diagnosis/)).toBeInTheDocument();
  });

  it("labels synthetic test checkpoints and surfaces failed jobs", async () => {
    let calls = 0;
    mockFetch((url) => {
      if (url.endsWith("/predict")) {
        return { inference_id: "inf_2", slide_id: "slide_a", model_id: "synthetic", feature_id: "feat_1",
                 status: "queued", job: job({ job_id: "job_0000000000000009", job_type: "inference", status: "queued" }) };
      }
      calls += 1;
      return status({
        models: [{ model_id: "synthetic", status: "available", class_names: ["a", "b"],
                   provenance: "synthetic_test_fixture" }],
        recent_jobs: calls > 1
          ? [job({ job_id: "job_0000000000000009", job_type: "inference", status: "failed",
                   error_code: "incompatible_model", error_message: "patch output_width mismatch" })]
          : [],
      });
    });
    render(<AnalysisPanel slideId="slide_a" />);
    expect(await screen.findByTestId("analysis-synthetic-model")).toBeInTheDocument();
    fireEvent.click(screen.getByTestId("analysis-predict"));
    const failed = await screen.findByTestId("analysis-job-failed");
    expect(failed).toHaveTextContent("The model checkpoint does not match this data.");
    expect(failed).toHaveTextContent("incompatible_model");
    expect(failed).toHaveTextContent("patch output_width mismatch");
  });
  it("modelConfidence prefers calibrated probabilities and flags raw ones", () => {
    const calibrated = makeResult({ calibrated_class_probabilities: { alpha: 0.4, beta: 0.6 } });
    expect(modelConfidence(calibrated)).toEqual({ value: 0.6, calibrated: true });
    expect(modelConfidence(makeResult())).toEqual({ value: 0.75, calibrated: false });
    expect(modelConfidence(makeResult({ calibrated_class_probabilities: null }))).toEqual({ value: 0.75, calibrated: false });
  });

  it("tags uncalibrated softmax when no calibration is present", async () => {
    mockFetch(() => predictionStatus(makeResult()));
    render(<AnalysisPanel slideId="slide_a" />);
    expect(await screen.findByTestId("analysis-confidence-heading")).toHaveTextContent("Model confidence (not severity)");
    expect(screen.getByTestId("analysis-confidence-uncalibrated")).toHaveTextContent("uncalibrated softmax");
    expect(screen.queryByTestId("analysis-confidence-calibrated")).not.toBeInTheDocument();
    expect(screen.getByText("75.0%")).toBeInTheDocument();
  });
  it("shows temperature-calibrated model confidence, scope and held-out-not-evaluated line", async () => {
    const result = makeResult({
      calibrated_class_probabilities: { alpha: 0.4, beta: 0.6 },
      calibrated_class_probabilities_display: { alpha: "40.0%", beta: "60.0%" },
      calibration: { method: "temperature_scaling", temperature: 1.8, source: "cv_oof" },
    });
    mockFetch(() =>
      predictionStatus(result, {
        variant: "V0",
        honesty_level: "TRAINED-ON-REAL",
        held_out_test_status: "not_yet_evaluated",
        cv_estimate: { metric: "roc_auc", mean: 0.9, ci95: [0.85, 0.95], label: "model-selection estimate" },
        calibration_method: "temperature_scaling",
        scope_statement: SCOPE_STATEMENT,
      }),
    );
    const { container } = render(<AnalysisPanel slideId="slide_a" />);
    expect(await screen.findByTestId("analysis-confidence-calibrated")).toHaveTextContent("temperature-calibrated");
    expect(screen.queryByTestId("analysis-confidence-uncalibrated")).not.toBeInTheDocument();
    expect(screen.getByText("60.0%")).toBeInTheDocument(); // calibrated value shown at the top level
    expect(screen.getByTestId("analysis-scope-statement").textContent).toBe(SCOPE_STATEMENT);
    const line = screen.getByTestId("analysis-model-card-line");
    expect(line).toHaveTextContent("TRAINED-ON-REAL");
    expect(line).toHaveTextContent("CV ROC-AUC 0.900 (95 % CI 0.850–0.950), model-selection estimate");
    expect(screen.getByTestId("analysis-held-out-status")).toHaveTextContent("Held-out test: not yet evaluated");

    // Wording rule (D-34 as reconciled, P-2): minus the disclaimer, the backend result disclaimer and the scope
    // statement, the rendered panel text carries no severity / diagnosis / detection wording.
    const rendered = (container.textContent ?? "")
      .split("(not severity)").join("")
      .split(RESULT_DISCLAIMER).join("")
      .split(SCOPE_STATEMENT).join("");
    expect(rendered).not.toMatch(FORBIDDEN_WORDING);
    expect(container.textContent).toContain(RESULT_DISCLAIMER);

    // Static check: every string Phase 7 adds is free of the words except "(not severity)".
    for (const text of Object.values(PHASE7_UI_STRINGS)) {
      expect(text.split("(not severity)").join("")).not.toMatch(FORBIDDEN_WORDING);
    }
  });

  it("states CI n/a and an evaluated held-out status without inventing numbers", async () => {
    mockFetch(() =>
      predictionStatus(makeResult(), {
        honesty_level: "TRAINED-ON-REAL",
        held_out_test_status: "evaluated",
        cv_estimate: { metric: "roc_auc", mean: 0.8, ci95: null, label: "model-selection estimate" },
      }),
    );
    render(<AnalysisPanel slideId="slide_a" />);
    expect(await screen.findByTestId("analysis-model-card-line")).toHaveTextContent("CI n/a");
    expect(screen.getByTestId("analysis-held-out-status")).toHaveTextContent("Held-out test: evaluated");
    expect(screen.queryByTestId("analysis-scope-statement")).not.toBeInTheDocument();
  });

  it("renders backend display strings instead of float rounding", async () => {
    // 0.8825 and 0.1175 are float-rounding traps: (p * 100).toFixed(1) would show 88.3% / 11.8%.
    mockFetch(() =>
      predictionStatus(
        makeResult({
          predicted_class: "alpha",
          predicted_index: 0,
          class_probabilities: { alpha: 0.8825, beta: 0.1175 },
          class_probabilities_display: { alpha: "88.2%", beta: "11.7%" },
        }),
      ),
    );
    render(<AnalysisPanel slideId="slide_a" />);
    expect(await screen.findByText("88.2%")).toBeInTheDocument();
    expect(screen.getByText("11.7%")).toBeInTheDocument();
    expect(screen.queryByText("88.3%")).not.toBeInTheDocument();
    expect(screen.queryByText("11.8%")).not.toBeInTheDocument();
  });

  it("shows n/a for a class without a display string", async () => {
    mockFetch(() =>
      predictionStatus(
        makeResult({
          class_probabilities: { alpha: 0.25, beta: 0.75 },
          class_probabilities_display: { beta: "75.0%" },
        }),
      ),
    );
    render(<AnalysisPanel slideId="slide_a" />);
    expect(await screen.findByText("75.0%")).toBeInTheDocument();
    const alpha = screen.getByText("alpha").closest("li")!;
    expect(alpha.querySelector(".analysis-probs__value")).toHaveTextContent(/^n\/a$/);
    expect(screen.queryByText("0.0%")).not.toBeInTheDocument();
  });

  it("does not crash when the CV mean or CI is missing", async () => {
    mockFetch(() =>
      predictionStatus(makeResult(), {
        honesty_level: "TRAINED-ON-REAL",
        held_out_test_status: "not_yet_evaluated",
        cv_estimate: { metric: "roc_auc", mean: null, ci95: null, label: "model-selection estimate" },
      }),
    );
    render(<AnalysisPanel slideId="slide_a" />);
    const line = await screen.findByTestId("analysis-model-card-line");
    expect(line).toHaveTextContent("CV ROC-AUC n/a");
    expect(line).toHaveTextContent("CI n/a");
    expect(screen.getByTestId("analysis-predicted-class")).toHaveTextContent("beta");
    expect(screen.getByTestId("analysis-held-out-status")).toHaveTextContent("Held-out test: not yet evaluated");
  });

  it("states that a model without a card has no documented performance", async () => {
    mockFetch(() => predictionStatus(makeResult(), { honesty_level: null }));
    render(<AnalysisPanel slideId="slide_a" />);
    expect(await screen.findByTestId("analysis-model-card-line")).toHaveTextContent(
      "No model card: performance not documented",
    );
    expect(screen.getByTestId("analysis-model-card-line").textContent).not.toMatch(FORBIDDEN_WORDING);
    expect(screen.queryByTestId("analysis-held-out-status")).not.toBeInTheDocument();
  });

  // Phase 9 (D-24): deployed default, multi-encoder result line, pipeline version.
  const DUAL_IDS = ["resnet50_trunc_imagenet", "swin_tiny_in22k_imagenet"];
  const swinEncoder = { ...encoder, encoder_id: DUAL_IDS[1], display_name: "Swin-T" };
  const cacheFor = (encoder_id: string, feature_id: string) => ({
    feature_id, extraction_id: extraction.extraction_id, patch_count: 40, embedding_dim: 1024,
    encoder_id, encoder_version: "1.0.0",
  });
  const v0Model: ModelInfo = {
    model_id: "v0_model", status: "available", class_names: ["alpha", "beta"], task_name: "Task X",
    encoder_id: DUAL_IDS[0], provenance: "trained_on_labeled_data", deployed: false,
  };
  const v4Model: ModelInfo = {
    model_id: "v4_model", status: "available", class_names: ["alpha", "beta"], task_name: "Task X",
    encoder_ids: DUAL_IDS, provenance: "trained_on_labeled_data", deployed: true, fusion: "dual_path",
  };

  it("selects the deployed model by default", async () => {
    mockFetch(() => status({ encoders: [encoder, swinEncoder], models: [v0Model, v4Model] }));
    render(<AnalysisPanel slideId="slide_a" />);
    const select = (await screen.findByTestId("analysis-model-select")) as HTMLSelectElement;
    expect(select.value).toBe("v4_model");
  });

  it("shows all encoder ids for a multi-encoder result", async () => {
    mockFetch(() =>
      status({
        encoders: [encoder, swinEncoder],
        models: [v4Model],
        feature_caches: [cacheFor(DUAL_IDS[0], "feat_a"), cacheFor(DUAL_IDS[1], "feat_b")],
        inference_results: [
          makeResult({ model_id: "v4_model", encoder_ids: DUAL_IDS, pipeline_version: "1.1.0",
                       feature_cache_ids: ["feat_a", "feat_b"] }),
        ],
      }),
    );
    render(<AnalysisPanel slideId="slide_a" />);
    const view = await screen.findByTestId("analysis-prediction");
    expect(view).toHaveTextContent(DUAL_IDS.join(" + "));
    expect(screen.getByTestId("analysis-pipeline-version")).toHaveTextContent("Pipeline 1.1.0");
  });

  it("still renders the single encoder line for a 1.0.0 result without encoder_ids", async () => {
    mockFetch(() => predictionStatus(makeResult()));
    render(<AnalysisPanel slideId="slide_a" />);
    const view = await screen.findByTestId("analysis-prediction");
    expect(view).toHaveTextContent(encoder.encoder_id);
    expect(view.textContent).not.toContain("undefined");
    expect(screen.getByTestId("analysis-pipeline-version")).toHaveTextContent("Pipeline 1.0.0");
  });

  it("an explicit model selection overrides the deployed default", async () => {
    mockFetch(() => status({ encoders: [encoder, swinEncoder], models: [v0Model, v4Model] }));
    const { rerender } = render(<AnalysisPanel slideId="slide_a" />);
    const select = (await screen.findByTestId("analysis-model-select")) as HTMLSelectElement;
    expect(select.value).toBe("v4_model");
    fireEvent.change(select, { target: { value: "v0_model" } });
    expect((screen.getByTestId("analysis-model-select") as HTMLSelectElement).value).toBe("v0_model");
    rerender(<AnalysisPanel slideId="slide_a" refreshKey={0} />);
    expect((screen.getByTestId("analysis-model-select") as HTMLSelectElement).value).toBe("v0_model");
  });

  // Phase 20D-D5: the experimental M1 model is selectable, visibly experimental, and never the default.
  const phikonEncoder = {
    ...encoder,
    encoder_id: "phikon_v2",
    display_name: "Phikon-v2 (Owkin pathology foundation model)",
  };
  const m1Model: ModelInfo = {
    model_id: "m1_model", status: "available", class_names: ["alpha", "beta"], task_name: "Task X",
    encoder_ids: ["phikon_v2"], provenance: "trained_on_labeled_data", deployed: false,
    experimental: true,
    inference_override_note:
      "Recorded inference override: mixer_config.scan_backend -> reference. Reference logits agree within 2e-3.",
  };

  it("keeps the deployed default when an experimental model is listed", async () => {
    mockFetch(() => status({ encoders: [encoder, swinEncoder, phikonEncoder], models: [v0Model, v4Model, m1Model] }));
    render(<AnalysisPanel slideId="slide_a" />);
    const select = (await screen.findByTestId("analysis-model-select")) as HTMLSelectElement;
    expect(select.value).toBe("v4_model");
    expect(screen.queryByTestId("analysis-model-experimental")).not.toBeInTheDocument();
    expect(screen.queryByTestId("analysis-model-override-note")).not.toBeInTheDocument();
  });

  it("marks the experimental model with its badge, ADR-75 note and override note", async () => {
    mockFetch(() => status({ encoders: [encoder, swinEncoder, phikonEncoder], models: [v0Model, v4Model, m1Model] }));
    const { container } = render(<AnalysisPanel slideId="slide_a" />);
    const select = (await screen.findByTestId("analysis-model-select")) as HTMLSelectElement;
    fireEvent.change(select, { target: { value: "m1_model" } });
    expect(await screen.findByTestId("analysis-model-experimental")).toBeInTheDocument();
    expect(screen.getByTestId("analysis-model-experimental-badge")).toHaveTextContent(
      PHASE20D05_UI_STRINGS.experimentalBadge,
    );
    expect(screen.getByTestId("analysis-model-experimental")).toHaveTextContent("not selected under ADR-75");
    expect(screen.getByTestId("analysis-model-override-note")).toHaveTextContent(
      "mixer_config.scan_backend -> reference",
    );
    // the panel requests the M1 encoder (phikon_v2), never the V4 encoders
    expect(screen.getByTestId("analysis-encoder-row-phikon_v2")).toBeInTheDocument();

    // Wording rule (D-34 as reconciled, P-2): the new strings carry no severity / diagnosis / detection wording.
    for (const text of Object.values(PHASE20D05_UI_STRINGS)) {
      expect(text.split("(not severity)").join("")).not.toMatch(FORBIDDEN_WORDING);
    }
    expect(container.textContent ?? "").not.toMatch(FORBIDDEN_WORDING);
  });

  it("renders the card qualifiers", async () => {
    const REFIT = "Refit on all 150 slides with a fixed epoch count; no held-out data was used.";
    const CALIB = "Temperature fitted on out-of-fold logits of the CV folds.";
    mockFetch(() =>
      predictionStatus(makeResult(), {
        honesty_level: "TRAINED-ON-REAL", refit_note: REFIT, calibration_note: CALIB,
        cv_estimate: { metric: "roc_auc", mean: 0.9, ci95: [0.85, 0.95], label: "model-selection estimate" },
      }),
    );
    const { unmount } = render(<AnalysisPanel slideId="slide_a" />);
    expect(await screen.findByTestId("analysis-model-refit-note")).toHaveTextContent(REFIT);
    expect(screen.getByTestId("analysis-model-calibration-note")).toHaveTextContent(CALIB);
    expect(screen.getByTestId("analysis-model-qualifiers")).toHaveTextContent(PHASE9_UI_STRINGS.qualifiersSummary);
    // the CV estimate keeps its Phase 7 wording next to the qualifiers
    expect(screen.getByTestId("analysis-model-card-line")).toHaveTextContent("model-selection estimate");
    unmount();

    mockFetch(() => predictionStatus(makeResult(), { honesty_level: "TRAINED-ON-REAL" }));
    render(<AnalysisPanel slideId="slide_a" />);
    await screen.findByTestId("analysis-model-card-line");
    expect(screen.queryByTestId("analysis-model-qualifiers")).not.toBeInTheDocument();
  });

  it("reports selection to parent", async () => {
    let current = predictionStatus(makeResult());
    mockFetch(() => current);
    const onSelectionChange = vi.fn();
    const { rerender, unmount } = render(
      <AnalysisPanel slideId="slide_a" refreshKey={0} onSelectionChange={onSelectionChange} />,
    );
    await screen.findByTestId("analysis-prediction");

    const last = () => onSelectionChange.mock.calls[onSelectionChange.mock.calls.length - 1][0];
    await waitFor(() => expect(last().result?.inference_id).toBe("inf_1"));
    expect(last().slideId).toBe("slide_a");
    expect(last().extraction).toEqual(extraction);
    expect(last().model.model_id).toBe("model_x");
    expect(last().result.predicted_class).toBe("beta");
    expect(last().activeInferenceJob).toBeNull();
    expect(last().loadError).toBeNull();
    // featureCacheReady mirrors the panel's own allFeaturesCached (the one feat_1 cache is listed, and the panel says so).
    expect(last().featureCacheReady).toBe(true);
    expect(screen.getByTestId("analysis-features-ready")).toBeInTheDocument();

    // An unchanged poll (a fresh but identical status object) does not report again.
    const callsAfterFirstLoad = onSelectionChange.mock.calls.length;
    rerender(<AnalysisPanel slideId="slide_a" refreshKey={1} onSelectionChange={onSelectionChange} />);
    await waitFor(() => expect(screen.getByTestId("analysis-prediction")).toBeInTheDocument());
    await new Promise((resolve) => setTimeout(resolve, 30));
    expect(onSelectionChange.mock.calls.length).toBe(callsAfterFirstLoad);

    // A later status with an active inference job reports again with that job.
    const running = job({ job_type: "inference", job_id: "job_inf_running", status: "running" });
    current = { ...current, active_jobs: [running] };
    rerender(<AnalysisPanel slideId="slide_a" refreshKey={2} onSelectionChange={onSelectionChange} />);
    await waitFor(() => expect(last().activeInferenceJob?.job_id).toBe("job_inf_running"));
    expect(onSelectionChange.mock.calls.length).toBeGreaterThan(callsAfterFirstLoad);
    unmount();
  });

  it("reports featureCacheReady false when the model's feature cache is missing", async () => {
    mockFetch(() => status({ models: [{ model_id: "model_x", status: "available", class_names: ["alpha", "beta"], task_name: "Task X", provenance: "trained_on_labeled_data" }] }));
    const onSelectionChange = vi.fn();
    const { unmount } = render(<AnalysisPanel slideId="slide_a" onSelectionChange={onSelectionChange} />);
    await screen.findByTestId("analysis-features-missing");
    const calls = onSelectionChange.mock.calls;
    expect(calls[calls.length - 1][0].featureCacheReady).toBe(false);
    expect(calls[calls.length - 1][0].result).toBeNull();
    unmount();
  });

  it("reports a null slide selection without a fetch", () => {
    const fetchMock = mockFetch(() => status());
    const onSelectionChange = vi.fn();
    const { unmount } = render(<AnalysisPanel slideId={null} onSelectionChange={onSelectionChange} />);
    expect(fetchMock).not.toHaveBeenCalled();
    expect(onSelectionChange).toHaveBeenCalledTimes(1);
    expect(onSelectionChange.mock.calls[0][0]).toMatchObject({
      slideId: null, status: null, extraction: null, model: null, result: null, activeInferenceJob: null, featureCacheReady: false,
    });
    unmount();
  });

  it("reported selections stay slide-consistent across a slide switch (CR-FE-01)", async () => {
    let releaseB: (v: AnalysisStatusResponse) => void = () => {};
    const heldB = new Promise<AnalysisStatusResponse>((resolve) => {
      releaseB = resolve;
    });
    const fn = vi.fn(async (url: string) => {
      const body = String(url).includes("/slide_b/")
        ? await heldB
        : predictionStatus(makeResult());
      return new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
    });
    vi.stubGlobal("fetch", fn);
    const onSelectionChange = vi.fn();
    const { rerender, unmount } = render(<AnalysisPanel slideId="slide_a" onSelectionChange={onSelectionChange} />);
    await screen.findByTestId("analysis-prediction");
    await waitFor(() => {
      const calls = onSelectionChange.mock.calls;
      expect(calls[calls.length - 1][0].status?.slide_id).toBe("slide_a");
    });

    rerender(<AnalysisPanel slideId="slide_b" onSelectionChange={onSelectionChange} />);
    await waitFor(() => {
      const calls = onSelectionChange.mock.calls;
      expect(calls[calls.length - 1][0].slideId).toBe("slide_b");
    });
    // Slide A's prediction is not rendered for B either.
    expect(screen.queryByTestId("analysis-prediction")).not.toBeInTheDocument();
    for (const [sel] of onSelectionChange.mock.calls) {
      expect(sel.status === null || sel.status.slide_id === sel.slideId).toBe(true);
    }
    releaseB(status({ slide_id: "slide_b", inference_results: [] }));
    await waitFor(() => {
      const calls = onSelectionChange.mock.calls;
      expect(calls[calls.length - 1][0].status?.slide_id).toBe("slide_b");
    });
    for (const [sel] of onSelectionChange.mock.calls) {
      expect(sel.status === null || sel.status.slide_id === sel.slideId).toBe(true);
    }
    unmount();
  });

  it("A -> B -> A: a report carries A's status only after A's refetch resolves (adjacency)", async () => {
    let releaseB: (v: AnalysisStatusResponse) => void = () => {};
    const heldB = new Promise<AnalysisStatusResponse>((resolve) => {
      releaseB = resolve;
    });
    let releaseA2: (v: AnalysisStatusResponse) => void = () => {};
    const heldA2 = new Promise<AnalysisStatusResponse>((resolve) => {
      releaseA2 = resolve;
    });
    let aFetches = 0;
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => {
        let body: AnalysisStatusResponse;
        if (String(url).includes("/slide_b/")) body = await heldB;
        else {
          aFetches += 1;
          body = aFetches === 1 ? predictionStatus(makeResult()) : await heldA2;
        }
        return new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
      }),
    );
    const onSelectionChange = vi.fn();
    const consistent = () => {
      for (const [sel] of onSelectionChange.mock.calls) {
        expect(sel.status === null || sel.status.slide_id === sel.slideId).toBe(true);
      }
    };
    const last = () => onSelectionChange.mock.calls[onSelectionChange.mock.calls.length - 1][0];
    const { rerender, unmount } = render(<AnalysisPanel slideId="slide_a" onSelectionChange={onSelectionChange} />);
    await screen.findByTestId("analysis-prediction");

    rerender(<AnalysisPanel slideId="slide_b" onSelectionChange={onSelectionChange} />);
    await waitFor(() => expect(last().slideId).toBe("slide_b"));
    rerender(<AnalysisPanel slideId="slide_a" onSelectionChange={onSelectionChange} />);
    await waitFor(() => expect(last().slideId).toBe("slide_a"));
    // A is back but its refetch is still pending: no payload is reported for it and none is rendered.
    expect(last().status).toBeNull();
    expect(last().result).toBeNull();
    expect(screen.queryByTestId("analysis-prediction")).not.toBeInTheDocument();
    // B's late answer must not leak under A either.
    releaseB(status({ slide_id: "slide_b", inference_results: [] }));
    await new Promise((resolve) => setTimeout(resolve, 30));
    expect(last().status).toBeNull();

    releaseA2(predictionStatus(makeResult()));
    await waitFor(() => expect(last().status?.slide_id).toBe("slide_a"));
    expect(last().result?.inference_id).toBe("inf_1");
    consistent();
    unmount();
  });

  it("switching away from a slide with an active job stops polling that slide", async () => {
    const fetched: string[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => {
        fetched.push(String(url));
        const body = String(url).includes("/slide_b/")
          ? status({ slide_id: "slide_b" })
          : status({
              models: [{ model_id: "model_x", status: "available", class_names: ["alpha", "beta"], provenance: "trained_on_labeled_data" }],
              active_jobs: [job({ job_type: "inference", status: "running" })],
            });
        return new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
      }),
    );
    const { rerender, unmount } = render(<AnalysisPanel slideId="slide_a" />);
    await screen.findByTestId("analysis-inference-running");
    rerender(<AnalysisPanel slideId="slide_b" />);
    await screen.findByTestId("analysis-patch-ready");
    const aCallsAtSwitch = fetched.filter((u) => u.includes("/slide_a/")).length;
    // POLL_MS is 1000 ms: wait past one full period.
    await new Promise((resolve) => setTimeout(resolve, 1300));
    expect(fetched.filter((u) => u.includes("/slide_a/")).length).toBe(aCallsAtSwitch);
    expect(screen.queryByTestId("analysis-inference-running")).not.toBeInTheDocument();
    unmount();
  });

  // Phase 20E-01: readable model names, job timing, other-results list.
  const labelledV4: ModelInfo = {
    model_id: "v4_model", status: "available", class_names: ["alpha", "beta"], task_name: "Task X",
    encoder_ids: DUAL_IDS, provenance: "trained_on_labeled_data", deployed: true, fusion: "dual_path",
    display_label: "V4 · ConvNeXt V2-Tiny + Swin-T (deployed)", variant_id: "V4", role: "deployed",
  };
  const labelledV0: ModelInfo = {
    model_id: "v0_model", status: "available", class_names: ["alpha", "beta"], task_name: "Task X",
    encoder_id: DUAL_IDS[0], provenance: "trained_on_labeled_data", deployed: false,
    display_label: "V0 · ResNet-50 (baseline)", variant_id: "V0", role: "baseline",
  };

  it("shows readable labels in the model select with the raw id as title", async () => {
    mockFetch(() => status({ encoders: [encoder, swinEncoder], models: [labelledV0, labelledV4] }));
    render(<AnalysisPanel slideId="slide_a" />);
    const select = await screen.findByTestId("analysis-model-select");
    const options = within(select as HTMLElement).getAllByRole("option");
    const option = options.find((o) => (o as HTMLOptionElement).value === "v4_model");
    expect(option).toHaveTextContent("V4 · ConvNeXt V2-Tiny + Swin-T (deployed)");
    expect(option).toHaveAttribute("title", "v4_model");
  });

  it("shows the readable label and the raw id in the prediction Model row", async () => {
    mockFetch(() =>
      status({
        encoders: [encoder, swinEncoder],
        models: [labelledV4],
        feature_caches: [cacheFor(DUAL_IDS[0], "feat_a"), cacheFor(DUAL_IDS[1], "feat_b")],
        inference_results: [makeResult({ model_id: "v4_model" })],
      }),
    );
    render(<AnalysisPanel slideId="slide_a" />);
    const row = await screen.findByTestId("analysis-result-model");
    expect(row).toHaveTextContent("V4 · ConvNeXt V2-Tiny + Swin-T (deployed)");
    expect(row).toHaveTextContent("v4_model");
  });

  it("collapses the experimental override note into Technical details", async () => {
    mockFetch(() => status({ encoders: [encoder, swinEncoder, phikonEncoder], models: [v0Model, v4Model, m1Model] }));
    render(<AnalysisPanel slideId="slide_a" />);
    const select = (await screen.findByTestId("analysis-model-select")) as HTMLSelectElement;
    fireEvent.change(select, { target: { value: "m1_model" } });
    const details = await screen.findByTestId("analysis-model-override-details");
    expect(details.tagName).toBe("DETAILS");
    expect(details).toHaveTextContent("Technical details");
    expect(screen.getByTestId("analysis-model-experimental")).toHaveTextContent("not selected under ADR-75");
  });

  it("shows elapsed time and a simple ETA while a job runs", async () => {
    const started = new Date(Date.now() - 120_000).toISOString();
    mockFetch(() =>
      status({
        active_jobs: [
          job({ job_type: "feature_extraction", status: "running", progress_done: 20, progress_total: 40,
                started_at: started }),
        ],
      }),
    );
    render(<AnalysisPanel slideId="slide_a" />);
    const timing = await screen.findByTestId("analysis-feature-running-timing");
    expect(timing.textContent).toMatch(/Elapsed 2 min \d+ s · about 2 min \d+ s left/);
  });

  it("lists other models' results on this slide and selects on click", async () => {
    mockFetch(() =>
      status({
        encoders: [encoder, swinEncoder],
        models: [labelledV0, labelledV4],
        feature_caches: [cacheFor(DUAL_IDS[0], "feat_a"), cacheFor(DUAL_IDS[1], "feat_b")],
        inference_results: [makeResult({ model_id: "v4_model" }), makeResult({ inference_id: "inf_2", model_id: "v0_model" })],
      }),
    );
    const { container } = render(<AnalysisPanel slideId="slide_a" />);
    const section = await screen.findByTestId("analysis-other-results");
    expect(section).toHaveTextContent("Results on this slide");
    const row = screen.getByTestId("analysis-other-result-v0_model");
    expect(row).toHaveTextContent("V0 · ResNet-50 (baseline)");
    expect(row).toHaveTextContent("beta");
    expect(row).toHaveTextContent("75.0%");
    fireEvent.click(row);
    await waitFor(() =>
      expect((screen.getByTestId("analysis-model-select") as HTMLSelectElement).value).toBe("v0_model"),
    );
    // Neutral wording only: no comparison word anywhere in the new surfaces.
    expect(container.textContent ?? "").not.toMatch(/\b(better|worse|best|outperform\w*|significant)\b/i);
  });
});

// ---- Phase 16 (16-19): the held-out ROC-AUC line on the panel (D-36, UI-SPEC "AnalysisPanel held-out line") -----------------------

const HELD_OUT_LABEL = "held-out estimate (site-disjoint test; 30 patients, 5 institutions; test accessed 1 time(s))";

/** An evaluated, TRAINED-ON-REAL model card summary with a usable held-out block (S1); overrides turn it into the other states. */
function heldOutModel(overrides: Partial<ModelInfo> = {}): Partial<ModelInfo> {
  return {
    variant: "V0",
    honesty_level: "TRAINED-ON-REAL",
    held_out_test_status: "evaluated",
    held_out_roc_auc: { value: 0.857, ci95: [0.712, 0.951], n_patients: 30, n_institutions: 5, label: HELD_OUT_LABEL },
    held_out_test_access_count: 1,
    held_out_rerun_count: 0,
    cv_estimate: { metric: "roc_auc", mean: 0.9, ci95: [0.85, 0.95], label: "model-selection estimate" },
    ...overrides,
  };
}

function renderPanel(lang: Lang = "en") {
  window.localStorage.setItem(LANG_STORAGE_KEY, lang);
  return render(
    <I18nProvider>
      <AnalysisPanel slideId="slide_a" />
    </I18nProvider>,
  );
}

describe("AnalysisPanel held-out line (Phase 16)", () => {
  afterEach(() => {
    window.localStorage.clear();
  });

  it("shows the held-out ROC-AUC with CI, n and access count when evaluated", async () => {
    mockFetch(() => predictionStatus(makeResult(), heldOutModel()));
    renderPanel();
    const span = await screen.findByTestId("analysis-held-out-status");
    expect(span).toHaveTextContent(
      "Held-out ROC-AUC 0.857 (95 % CI 0.712–0.951) · 30 patients, site-disjoint · test accessed 1 time(s)",
    );
    // Block-level, un-muted line (S1): the span carries the analysis-held-out class and no " · " joins it to the CV clause.
    expect(span).toHaveClass("analysis-held-out");
    const line = screen.getByTestId("analysis-model-card-line");
    expect(line.textContent).toContain("model-selection estimate");
    expect(line.textContent).not.toMatch(/model-selection estimate\) · Held-out/);
    expect(line.textContent).not.toContain("Held-out test: evaluated");
    // The caption names both estimates, directly below the line.
    const caption = screen.getByTestId("analysis-held-out-caption");
    expect(caption).toHaveTextContent(
      "Held-out estimate, separate from the model-selection estimate above. Small test set: wide CI, so models cannot be ranked on it.",
    );
    expect(caption).not.toHaveClass("analysis-held-out-caption--caution");
    expect(line.nextElementSibling).toBe(caption);
  });
  it("shows a recomputed count and the multiple-access caption", async () => {
    mockFetch(() => predictionStatus(makeResult(), heldOutModel({ held_out_test_access_count: 1, held_out_rerun_count: 1 })));
    const first = renderPanel();
    const once = await screen.findByTestId("analysis-held-out-status");
    expect(once).toHaveTextContent("test accessed 1 time(s) · recomputed 1 time(s)");
    // One access: the caption is the plain two-estimate caption on no tint (S2).
    expect(screen.getByTestId("analysis-held-out-caption")).not.toHaveClass("analysis-held-out-caption--caution");
    expect(screen.getByTestId("analysis-held-out-caption").textContent).not.toContain(en["modelcard.held_out.access_multiple"]);
    first.unmount();

    mockFetch(() => predictionStatus(makeResult(), heldOutModel({ held_out_test_access_count: 2, held_out_rerun_count: 0 })));
    renderPanel();
    const twice = await screen.findByTestId("analysis-held-out-status");
    // The real count is rendered, with no recomputed suffix at 0 reruns (S3).
    expect(twice).toHaveTextContent("test accessed 2 time(s)");
    expect(twice.textContent).not.toContain("recomputed");
    const caption = screen.getByTestId("analysis-held-out-caption");
    expect(caption).toHaveClass("analysis-held-out-caption--caution");
    expect(caption.textContent).toContain(en["analysis.held_out.caption"]);
    expect(caption.textContent).toContain(en["modelcard.held_out.access_multiple"]);
  });

  it("never shows numbers for a synthetic card", async () => {
    mockFetch(() => predictionStatus(makeResult(), heldOutModel({ honesty_level: "SYNTHETIC-TESTED" })));
    const { container } = renderPanel();
    const span = await screen.findByTestId("analysis-held-out-status");
    expect(span).toHaveTextContent(en["modelcard.held_out.synthetic"]);
    expect(span.textContent).toBe(en["modelcard.held_out.synthetic"]);
    // No digit of the held-out fixture and no caption anywhere in the panel line.
    for (const fragment of ["0.857", "0.712", "0.951", "30 patients", "Held-out ROC-AUC"]) {
      expect(container.textContent).not.toContain(fragment);
    }
    expect(screen.queryByTestId("analysis-held-out-caption")).not.toBeInTheDocument();
  });

  it.each<[string, Partial<ModelInfo>]>([
    ["a CI that is null", { held_out_roc_auc: { value: 0.857, ci95: null, n_patients: 30, n_institutions: 5, label: HELD_OUT_LABEL } }],
    ["a value that is null", { held_out_roc_auc: { value: null, ci95: [0.712, 0.951], n_patients: 30, n_institutions: 5, label: HELD_OUT_LABEL } }],
    ["no held_out_roc_auc field", { held_out_roc_auc: undefined }],
    ["a null held_out_roc_auc", { held_out_roc_auc: null }],
    ["an access count of 0", { held_out_test_access_count: 0 }],
    ["an absent access count", { held_out_test_access_count: undefined }],
    ["a non-integer access count", { held_out_test_access_count: 1.5 }],
    ["zero patients", { held_out_roc_auc: { value: 0.857, ci95: [0.712, 0.951], n_patients: 0, n_institutions: 5, label: HELD_OUT_LABEL } }],
    ["a label that is not the held-out label", { held_out_roc_auc: { value: 0.857, ci95: [0.712, 0.951], n_patients: 30, n_institutions: 5, label: "cv estimate" } }],
    ["a card that is not TRAINED-ON-REAL", { honesty_level: "UNVERIFIED-ENGINEERING" }],
  ])("keeps the unchanged evaluated string when the guard fails or the CI is missing (%s)", async (_name, overrides) => {
    mockFetch(() => predictionStatus(makeResult(), heldOutModel(overrides)));
    const { container } = renderPanel();
    const span = await screen.findByTestId("analysis-held-out-status");
    // Byte-identical to the Phase 7 string, inline after the " · " separator, no number and no caption.
    expect(span.textContent).toBe(PHASE7_UI_STRINGS.heldOutEvaluated);
    expect(span).not.toHaveClass("analysis-held-out");
    expect(screen.getByTestId("analysis-model-card-line").textContent).toContain(` · ${PHASE7_UI_STRINGS.heldOutEvaluated}`);
    expect(screen.queryByTestId("analysis-held-out-caption")).not.toBeInTheDocument();
    for (const fragment of ["0.857", "0.712", "0.951", "Held-out ROC-AUC"]) {
      expect(container.textContent).not.toContain(fragment);
    }
  });

  it("renders a decimal comma and the UNVERIFIED marker in VI", async () => {
    mockFetch(() => predictionStatus(makeResult(), heldOutModel()));
    renderPanel("vi");
    const span = await screen.findByTestId("analysis-held-out-status");
    expect(span.textContent).toContain("0,857");
    expect(span.textContent).toContain("0,712–0,951");
    expect(span.textContent).not.toMatch(/\d\.\d/);
    // The marker closes the evaluated line (S12); the EN line carries none (tracer test above).
    const marker = within(span).getByTestId("unverified-marker");
    expect(span.lastElementChild).toBe(marker);
    // One sentence never mixes decimal separators: the CV clause of the same paragraph uses the comma too.
    const line = screen.getByTestId("analysis-model-card-line");
    expect(line.textContent).toContain("0,900");
    expect(line.textContent).toContain("0,850–0,950");
    expect(line.textContent).not.toMatch(/\d\.\d/);
  });
});

describe("which patches are selected at first", () => {
  it("those of the model's result, not merely the first ones", async () => {
    const other = { ...extraction, extraction_id: "ext_ffffffffffffffff", patch_count: 7 };
    const model: ModelInfo = { model_id: "model_x", status: "available", class_names: ["LUAD", "LUSC"] } as ModelInfo;
    mockFetch(() => status({ patch_extractions: [other, extraction], models: [model], inference_results: [makeResult()] }));
    renderPanel();
    expect(await screen.findByTestId("analysis-extraction-select")).toHaveValue(extraction.extraction_id);
    expect(screen.getByTestId("analysis-prediction")).toBeInTheDocument();
  });
});
