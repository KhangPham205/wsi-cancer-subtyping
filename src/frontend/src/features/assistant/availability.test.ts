import { describe, expect, it } from "vitest";
import {
  assistantAvailability,
  nextPipelineStale,
  type AvailabilityInput,
  type AvailabilityReason,
} from "./availability";
import type { ScreeningResponse } from "../../services/api";
import type { AssistantStatus } from "./types";

function statusWith(over: Partial<AssistantStatus> = {}): AssistantStatus {
  return {
    schema_version: "assistant-status/1",
    enabled: true,
    checked_at: null,
    cache_ttl_s: 5,
    lang: "en",
    llm: {
      provider: "ollama",
      model: "qwen",
      state: "ready_warm",
      digest_pinned: null,
      digest_installed: null,
      server_version: null,
      loaded: true,
      size_vram: null,
      other_models_loaded: 0,
      busy: null,
    },
    embedder: { model: "bge-m3", state: "ready" },
    index: {
      state: "ready",
      reason_code: null,
      index_id: "idx_0123456789abcdef",
      kg_version: null,
      chunk_count: 270,
      doc_count: 21,
      evidence_languages: ["en"],
      built_at: null,
    },
    gpu: { state: "idle", holder: null },
    queue: {
      gpu: { running: 0, queued: 0 },
      cpu: { running: 0, queued: 0 },
    },
    languages: ["en", "vi"],
    ruleset_version: "rules_v1",
    versions: {
      router: "router_v1",
      prompts: "prompts_v1",
      glossary: "glossary_v1",
      texts: "safety_texts.v1",
      generation: "generation_v1",
      inference_pipeline: "1.1.0",
    },
    test_mode: { fake_provider: false, fixture_retriever: false, synthetic_models_allowed: false },
    can_generate: true,
    reasons: [],
    message: { key: "assistant.status.ready_warm", text: "Ready.", unverified: false, admin_hint: null },
    ...over,
  };
}

function screeningWith(over: Partial<ScreeningResponse> = {}): ScreeningResponse {
  return {
    schema_version: "screening/1",
    inference_id: "inf_0123456789abcdef",
    slide_id: "slide_test",
    model_id: "model_test",
    language: "en",
    synthetic: false,
    honesty_level: "TRAINED-ON-REAL",
    prediction: {
      predicted_class: "LUAD",
      class_names: ["LUAD", "LUSC"],
      class_display_names: { LUAD: "LUAD", LUSC: "LUSC" },
      class_display_unverified: false,
      confidence: { LUAD: 0.874, LUSC: 0.126 },
      predicted_confidence: 0.874,
      confidence_kind: "uncalibrated",
      raw_probabilities: null,
      calibration: null,
      band: null,
    },
    scope_text: "scope",
    scope_source: "safety_texts",
    texts_version: "safety_texts.v1",
    texts_sha256: "abc",
    model_card: { available: false, reason: null, summary: null },
    heatmap: { available: false, reason: null },
    pipeline_version: "1.1.0",
    disclaimer: "Not for diagnostic use.",
    ...over,
  };
}

function inputWith(over: Partial<AvailabilityInput> = {}): AvailabilityInput {
  return {
    inferenceId: "inf_0123456789abcdef",
    screening: screeningWith(),
    modelAvailable: true,
    status: statusWith(),
    statusError: false,
    inferenceStale: false,
    pipelineStale: false,
    ...over,
  };
}

describe("assistantAvailability", () => {
  it("enables everything when ready", () => {
    expect(assistantAvailability(inputWith())).toEqual({
      insight: null,
      qa: null,
      report: null,
      queued: false,
      coldHint: false,
    });
  });

  const reasonCases: Array<[AvailabilityReason, Partial<AvailabilityInput>]> = [
    ["model_unavailable", { modelAvailable: false }],
    ["no_inference", { inferenceId: null, screening: null }],
    ["inference_stale", { inferenceStale: true }],
    [
      "synthetic_refused",
      { screening: screeningWith({ synthetic: true, honesty_level: "SYNTHETIC-TESTED" }) },
    ],
    ["inference_pipeline_stale", { pipelineStale: true }],
    ["assistant_disabled", { status: statusWith({ reasons: ["assistant_disabled"], can_generate: false }) }],
    ["llm_unavailable", { status: statusWith({ reasons: ["llm_unavailable"], can_generate: false }) }],
    [
      "llm_unsupported_version",
      { status: statusWith({ reasons: ["llm_unsupported_version"], can_generate: false }) },
    ],
    ["llm_model_missing", { status: statusWith({ reasons: ["llm_model_missing"], can_generate: false }) }],
    ["llm_digest_mismatch", { status: statusWith({ reasons: ["llm_digest_mismatch"], can_generate: false }) }],
    ["index_unavailable", { status: statusWith({ reasons: ["index_unavailable"], can_generate: false }) }],
    ["index_incompatible", { status: statusWith({ reasons: ["index_incompatible"], can_generate: false }) }],
    ["status_unknown", { status: null, statusError: true }],
  ];

  for (const [reason, over] of reasonCases) {
    it(`ranks reason ${reason}`, () => {
      const got = assistantAvailability(inputWith(over));
      expect(got.insight).toBe(reason);
      if (reason === "inference_pipeline_stale") {
        // R-47 exemption: Q&A stays enabled for template answers.
        expect(got.qa).toBeNull();
        expect(got.report).toBe(reason);
      } else {
        expect(got.qa).toBe(reason);
      }
    });
  }

  it("queues without disabling on busy_gpu", () => {
    const got = assistantAvailability(
      inputWith({
        status: statusWith({
          llm: {
            provider: "ollama",
            model: "qwen",
            state: "busy_gpu",
            digest_pinned: null,
            digest_installed: null,
            server_version: null,
            loaded: true,
            size_vram: null,
            other_models_loaded: 0,
            busy: { purpose: "insight", job_type: "insight_report", stage: "generating", progress_pct: null },
          },
          gpu: {
            state: "busy",
            holder: { kind: "job", purpose: "insight", job_type: "insight_report", stage: "generating", progress_done: 1, progress_total: 5 },
          },
        }),
      }),
    );
    expect(got.queued).toBe(true);
    expect(got.insight).toBeNull();
    expect(got.qa).toBeNull();
  });

  it("sets the cold hint on ready_cold", () => {
    const got = assistantAvailability(
      inputWith({ status: statusWith({ llm: { ...statusWith().llm, state: "ready_cold" } }) }),
    );
    expect(got.coldHint).toBe(true);
    expect(got.insight).toBeNull();
  });

  it("pre-detects pipeline staleness from versions.inference_pipeline", () => {
    const got = assistantAvailability(
      inputWith({ screening: screeningWith({ pipeline_version: "1.0.0" }) }),
    );
    expect(got.insight).toBe("inference_pipeline_stale");
    expect(got.qa).toBeNull();
    expect(got.report).toBe("inference_pipeline_stale");
  });

  it("keeps the report allowed while the LLM is offline", () => {
    const got = assistantAvailability(
      inputWith({ status: statusWith({ reasons: ["llm_unavailable"], can_generate: false }) }),
    );
    expect(got.insight).toBe("llm_unavailable");
    expect(got.report).toBeNull();
  });

  it("ranks synthetic_refused above inference_pipeline_stale", () => {
    const got = assistantAvailability(
      inputWith({
        screening: screeningWith({ synthetic: true, honesty_level: "SYNTHETIC-TESTED" }),
        pipelineStale: true,
      }),
    );
    expect(got.insight).toBe("synthetic_refused");
  });
});

describe("nextPipelineStale (XR-07)", () => {
  it("sets the flag on a 409 and keeps it until the selection changes", () => {
    const first = nextPipelineStale(null, "inf_0123456789abcdef", true);
    expect(first).toEqual({ inferenceId: "inf_0123456789abcdef", stale: true });
    const kept = nextPipelineStale(first, "inf_0123456789abcdef", false);
    expect(kept.stale).toBe(true);
    const reset = nextPipelineStale(kept, "inf_aaaaaaaaaaaaaaaa", false);
    expect(reset).toEqual({ inferenceId: "inf_aaaaaaaaaaaaaaaa", stale: false });
  });
});
