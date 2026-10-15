import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { AnalysisPanel } from "./AnalysisPanel";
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

const RESULT_DISCLAIMER = "Research software output. Not a clinical diagnosis.";

function makeResult(overrides: Partial<InferenceResult> = {}): InferenceResult {
  return {
    inference_id: "inf_1", status: "completed", slide_id: "slide_a", slide_version: "1:1:1",
    extraction_id: extraction.extraction_id, task_id: "task_x", task_name: "Task X",
    model_id: "model_x", model_version: "1.0.0", model_architecture: "abmil",
    model_provenance: "trained_on_labeled_data", encoder_id: encoder.encoder_id, encoder_version: "1.0.0",
    encoder_category: encoder.category, feature_cache_id: "feat_1", feature_cache_hit: true,
    class_names: ["alpha", "beta"], predicted_class: "beta", predicted_index: 1,
    class_probabilities: { alpha: 0.25, beta: 0.75 }, patch_count: 40, attention_available: true,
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
      class_probabilities: { alpha: 0.25, beta: 0.75 }, patch_count: 40, attention_available: true,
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
    expect(await screen.findByTestId("analysis-job-failed")).toHaveTextContent("incompatible_model");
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
});
