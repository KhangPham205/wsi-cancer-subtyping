import { StrictMode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { I18nProvider } from "../../i18n";
import type { ScreeningResponse } from "../../services/api";
import { EvidenceDrawerProvider } from "./EvidenceDrawerContext";
import { InsightPanel, type InsightPanelProps } from "./InsightPanel";
import type { AssistantStatus, InsightResponse } from "./types";
import insightGeneratedEn from "./__fixtures__/answers/insight_generated_en.json";
import insightGeneratedViFromEn from "./__fixtures__/answers/insight_generated_vi_from_en.json";
import insightSyntheticEn from "./__fixtures__/answers/insight_synthetic_en.json";

const INF = "inf_0123456789abcdef";

beforeEach(() => {
  window.localStorage.clear();
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.localStorage.clear();
});

function screening(): ScreeningResponse {
  return {
    schema_version: "screening/1",
    inference_id: INF,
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
  };
}

function status(): AssistantStatus {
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
    queue: { gpu: { running: 0, queued: 0 }, cpu: { running: 0, queued: 0 } },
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
  };
}

const TEXTS_BODY = {
  lang: "en",
  texts: {
    "insight.heading": "AI Insight — what typically happens next",
    "insight.no_summary": "No insight has been generated yet.",
    "insight.older_configuration": "This insight comes from an older configuration. Generating a new one replaces it.",
    "badges.standard_response.label": "Standard response",
    "badges.standard_response.description": "Answered from retrieved evidence without model generation.",
  },
  unverified_keys: [],
};

function insightRow(answer: unknown = insightGeneratedEn, over: Record<string, unknown> = {}): InsightResponse {
  return {
    insight_id: "ins_1111111111111111",
    inference_id: INF,
    slide_id: "slide_test",
    language: "en",
    status: "completed",
    stage: null,
    tokens_out: 42,
    job: null,
    outcome: "generated",
    answer: answer as InsightResponse["answer"],
    error_code: null,
    error_message: null,
    synthetic: false,
    honesty_level: "TRAINED-ON-REAL",
    index_id: "idx_0123456789abcdef",
    is_current: true,
    stale: false,
    created_at: "2026-10-22T00:00:00Z",
    finished_at: "2026-10-22T00:00:01Z",
    ...over,
  } as InsightResponse;
}

function notFound(code = "insight_not_found") {
  return new Response(JSON.stringify({ error: { code, detail: `${code}.` } }), {
    status: 404,
    headers: { "Content-Type": "application/json" },
  });
}

interface RoutePlan {
  getInsight?: (lang: string) => Response;
  postInsight?: () => Response;
  pollInsight?: () => Response;
}

function stubRoutes(plan: RoutePlan) {
  const posts: string[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn((url: unknown, init?: { method?: string }) => {
      const href = String(url);
      const method = init?.method ?? "GET";
      if (href.includes("/api/assistant/safety-texts")) {
        return Promise.resolve(
          new Response(JSON.stringify(TEXTS_BODY), { status: 200, headers: { "Content-Type": "application/json" } }),
        );
      }
      if (method === "POST" && href.includes(`/api/inference/${INF}/insight`)) {
        posts.push(href);
        return Promise.resolve(plan.postInsight ? plan.postInsight() : notFound());
      }
      if (href.includes("/api/insights/")) {
        return Promise.resolve(plan.pollInsight ? plan.pollInsight() : notFound("insight_not_found"));
      }
      if (href.includes(`/api/inference/${INF}/insight`)) {
        const lang = href.includes("language=vi") ? "vi" : "en";
        return Promise.resolve(plan.getInsight ? plan.getInsight(lang) : notFound());
      }
      return Promise.reject(new Error(`unexpected fetch ${href}`));
    }),
  );
  return posts;
}

function baseProps(over: Partial<InsightPanelProps> = {}): InsightPanelProps {
  return {
    inferenceId: INF,
    screening: screening(),
    modelAvailable: true,
    status: status(),
    statusError: false,
    pipelineStale: false,
    inferenceStale: false,
    onPipelineConflict: () => {},
    onStaleConflict: () => {},
    ...over,
  };
}

function renderPanel(props: InsightPanelProps) {
  return render(
    <StrictMode>
      <I18nProvider>
        <EvidenceDrawerProvider>
          <InsightPanel {...props} />
        </EvidenceDrawerProvider>
      </I18nProvider>
    </StrictMode>,
  );
}

describe("InsightPanel", () => {
  it("issues no POST on mount and shows no_summary when both GETs 404", async () => {
    const posts = stubRoutes({});
    renderPanel(baseProps());
    expect(await screen.findByText("No insight has been generated yet.")).toBeDefined();
    expect(posts).toHaveLength(0);
    expect(screen.getByTestId("insight-generate")).toHaveTextContent("Generate AI Insight");
  });

  it("renders the cached current insight without POST", async () => {
    const posts = stubRoutes({
      getInsight: (lang) =>
        new Response(JSON.stringify(insightRow(lang === "vi" ? insightGeneratedViFromEn : insightGeneratedEn)), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
    });
    renderPanel(baseProps());
    expect(await screen.findByTestId("answer-renderer")).toBeDefined();
    expect(posts).toHaveLength(0);
  });

  it("Generate POSTs once and renders a 200 immediately", async () => {
    const posts = stubRoutes({
      postInsight: () =>
        new Response(JSON.stringify(insightRow()), { status: 200, headers: { "Content-Type": "application/json" } }),
    });
    renderPanel(baseProps());
    await screen.findByTestId("insight-generate");
    fireEvent.click(screen.getByTestId("insight-generate"));
    expect(await screen.findByTestId("answer-renderer")).toBeDefined();
    expect(posts).toHaveLength(1);
  });

  it("polls a 202 to completion with stage plus tokens and no percent", async () => {
    let polls = 0;
    const posts = stubRoutes({
      postInsight: () =>
        new Response(
          JSON.stringify(insightRow(null, { status: "running", stage: "generating", tokens_out: 7, outcome: null })),
          { status: 202, headers: { "Content-Type": "application/json" } },
        ),
      pollInsight: () => {
        polls += 1;
        if (polls === 1) {
          return new Response(
            JSON.stringify(insightRow(null, { status: "running", stage: "generating", tokens_out: 12, outcome: null })),
            { status: 200, headers: { "Content-Type": "application/json" } },
          );
        }
        return new Response(JSON.stringify(insightRow()), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      },
    });
    renderPanel(baseProps());
    await screen.findByTestId("insight-generate");
    fireEvent.click(screen.getByTestId("insight-generate"));
    const stage = await screen.findByTestId("insight-stage", undefined, { timeout: 5000 });
    expect(stage.textContent).toContain("tokens");
    expect(stage.textContent).not.toContain("%");
    expect(await screen.findByText("Generating · 12 tokens", undefined, { timeout: 5000 })).toBeDefined();
    expect(await screen.findByTestId("answer-renderer", undefined, { timeout: 5000 })).toBeDefined();
    expect(posts).toHaveLength(1);
  }, 15000);

  it("shows the repair-attempt line while generating", async () => {
    stubRoutes({
      postInsight: () =>
        new Response(
          JSON.stringify(
            insightRow(null, {
              status: "running",
              stage: "generating",
              tokens_out: 3,
              outcome: null,
              job: { message: "attempt 1/3" },
            }),
          ),
          { status: 202, headers: { "Content-Type": "application/json" } },
        ),
      pollInsight: () =>
        new Response(
          JSON.stringify(
            insightRow(null, {
              status: "running",
              stage: "generating",
              tokens_out: 3,
              outcome: null,
              job: { message: "attempt 1/3" },
            }),
          ),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
    });
    renderPanel(baseProps());
    await screen.findByTestId("insight-generate");
    fireEvent.click(screen.getByTestId("insight-generate"));
    expect(await screen.findByText("Repair attempt 1 of 3.", undefined, { timeout: 5000 })).toBeDefined();
  }, 15000);

  it("shows failed jobs as code plus message with Retry", async () => {
    stubRoutes({
      getInsight: () =>
        new Response(
          JSON.stringify(
            insightRow(null, { status: "failed", error_code: "llm_unavailable", error_message: "Down." }),
          ),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
    });
    renderPanel(baseProps());
    expect(await screen.findByText("[llm_unavailable] Down.", undefined, { timeout: 5000 })).toBeDefined();
    expect(screen.getByTestId("insight-generate")).toHaveTextContent("Retry");
  });

  it("renders the D-21 provenance footer", async () => {
    stubRoutes({
      getInsight: () =>
        new Response(JSON.stringify(insightRow()), { status: 200, headers: { "Content-Type": "application/json" } }),
    });
    renderPanel(baseProps());
    const footer = await screen.findByText(/Generated by test-model/, undefined, { timeout: 5000 });
    expect(footer.textContent).toContain("2 evidence passages");
    expect(footer.textContent).toContain("2/3 sentences cited");
  });

  it("disables Generate for llm_unavailable with the reason and the admin hint only from status", async () => {
    stubRoutes({});
    const blocked = status();
    blocked.can_generate = false;
    blocked.reasons = ["llm_unavailable"];
    blocked.message = {
      key: "assistant.status.server_unreachable",
      text: "Service not running.",
      unverified: false,
      admin_hint: "ollama serve",
    };
    renderPanel(baseProps({ status: blocked }));
    expect(await screen.findByTestId("assistant-disabled-reason")).toBeDefined();
    expect(screen.getByTestId("assistant-disabled-reason").textContent).toContain(
      "The language model service is not running.",
    );
    expect(screen.queryByTestId("insight-generate")).toBeNull();
    expect(screen.getByText("ollama serve")).toBeDefined();
    cleanup();
    const silent = status();
    silent.can_generate = false;
    silent.reasons = ["llm_unavailable"];
    stubRoutes({});
    renderPanel(baseProps({ status: silent }));
    await screen.findByTestId("assistant-disabled-reason");
    expect(screen.queryByText("ollama serve")).toBeNull();
  });

  it("marks a non-current insight with the older-configuration note", async () => {
    stubRoutes({
      getInsight: () =>
        new Response(JSON.stringify(insightRow(insightGeneratedEn, { is_current: false })), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
    });
    renderPanel(baseProps());
    expect(await screen.findByText(/older configuration/)).toBeDefined();
    expect(screen.getByTestId("insight-generate")).toBeDefined();
  });

  it("offers Generate in English when only the VI insight exists", async () => {
    stubRoutes({
      getInsight: (lang) =>
        lang === "vi"
          ? new Response(JSON.stringify(insightRow(insightGeneratedViFromEn, { language: "vi" })), {
              status: 200,
              headers: { "Content-Type": "application/json" },
            })
          : notFound(),
    });
    renderPanel(baseProps());
    const container = await screen.findByTestId("answer-renderer");
    expect(container.getAttribute("lang")).toBe("vi");
    expect(screen.getByTestId("insight-generate")).toHaveTextContent("Generate in English");
  });

  it("renders the synthetic watermark block", async () => {
    stubRoutes({
      getInsight: () =>
        new Response(JSON.stringify(insightRow(insightSyntheticEn)), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
    });
    renderPanel(baseProps());
    expect(await screen.findByTestId("synthetic-watermark")).toBeDefined();
  });

  it("keeps the existing insight readable on a 409 pipeline conflict and disables Generate", async () => {
    const onPipelineConflict = vi.fn();
    const conflict = new Response(
      JSON.stringify({ error: { code: "inference_pipeline_stale", detail: "Stale pipeline." } }),
      { status: 409, headers: { "Content-Type": "application/json" } },
    );
    const posts = stubRoutes({
      getInsight: () =>
        new Response(JSON.stringify(insightRow(insightGeneratedEn, { is_current: false })), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      postInsight: () => conflict,
    });
    const rendered = renderPanel(baseProps({ onPipelineConflict }));
    // The older insight renders with a Generate button; the POST 409s.
    const generate = await screen.findByTestId("insight-generate");
    fireEvent.click(generate);
    expect(await screen.findByText("[inference_pipeline_stale] Stale pipeline.", undefined, { timeout: 5000 }))
      .toBeDefined();
    expect(posts).toHaveLength(1);
    expect(onPipelineConflict).toHaveBeenCalled();
    // The parent remembers the flag: Generate disables, the answer stays.
    rendered.rerender(
      <StrictMode>
        <I18nProvider>
          <EvidenceDrawerProvider>
            <InsightPanel {...baseProps({ onPipelineConflict, pipelineStale: true })} />
          </EvidenceDrawerProvider>
        </I18nProvider>
      </StrictMode>,
    );
    expect(await screen.findByTestId("assistant-disabled-reason")).toBeDefined();
    expect(screen.getByTestId("assistant-disabled-reason").textContent).toContain("older inference pipeline");
    expect(screen.queryByTestId("insight-generate")).toBeNull();
    // The existing insight stays readable.
    expect(screen.getByTestId("answer-renderer")).toBeDefined();
  });
});
