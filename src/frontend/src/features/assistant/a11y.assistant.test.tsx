import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import axe from "axe-core";
import { I18nProvider } from "../../i18n";
import { AnswerRenderer } from "./AnswerRenderer";
import { EvidenceDrawer } from "./EvidenceDrawer";
import { EvidenceDrawerProvider } from "./EvidenceDrawerContext";
import { InsightPanel } from "./InsightPanel";
import { OutcomeBadge } from "./OutcomeBadge";
import { SourcesList } from "./SourcesList";
import { badgesFor } from "./answerModel";
import { parseAnswer } from "./parseAnswer";
import followupFallbackEn from "./__fixtures__/answers/followup_fallback_en.json";
import insightGeneratedEn from "./__fixtures__/answers/insight_generated_en.json";
import type { AssistantStatus, InsightResponse } from "./types";

/**
 * Accessibility gate (Phase 15, D-66): scoped axe scans over the assistant
 * section, the open drawer and the insight states report zero WCAG 2.1 AA
 * violations with the color-contrast rule off (contrast is token-measured,
 * not computed). The QAChat states join this file in 15-02.
 */
const AXE_OPTIONS = { rules: { "color-contrast": { enabled: false } } };

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const TEXTS_BODY = {
  lang: "en",
  texts: {
    "insight.heading": "AI Insight — what typically happens next",
    "insight.no_summary": "No insight has been generated yet.",
    "insight.older_configuration": "This insight comes from an older configuration.",
    "evidence.grounding_only": "Only grounded passages are shown.",
    "evidence.fixture_warning": "Test fixture — not medical guidance.",
    "evidence.source_revoked": "This source was revoked.",
    "attribution.original_language": "Original language: {language_name}.",
    "badges.standard_response.label": "Standard response",
    "badges.standard_response.description": "Answered from retrieved evidence without model generation.",
  },
  unverified_keys: [],
};

function stubAppFetch(answer: unknown) {
  vi.stubGlobal(
    "fetch",
    vi.fn((url: unknown, init?: { method?: string }) => {
      const href = String(url);
      if (href.includes("/api/assistant/safety-texts")) {
        return Promise.resolve(
          new Response(JSON.stringify(TEXTS_BODY), { status: 200, headers: { "Content-Type": "application/json" } }),
        );
      }
      if (href.includes("/api/evidence/")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({ index_id: "x", chunk_id: "y", source_status: "active", fixture: true }),
            { status: 200, headers: { "Content-Type": "application/json" } },
          ),
        );
      }
      if ((init?.method ?? "GET") === "GET" && href.includes("/api/inference/")) {
        return Promise.resolve(
          new Response(JSON.stringify(insightRow(answer)), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          }),
        );
      }
      return Promise.reject(new Error(`unexpected fetch ${href}`));
    }),
  );
}

function insightRow(answer: unknown): InsightResponse {
  return {
    insight_id: "ins_1111111111111111",
    inference_id: "inf_0123456789abcdef",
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
  } as InsightResponse;
}

function readyStatus(): AssistantStatus {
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

describe("assistant a11y", () => {
  it("reports zero violations on the ready insight section", async () => {
    stubAppFetch(insightGeneratedEn);
    const { container } = render(
      <I18nProvider>
        <EvidenceDrawerProvider>
          <main>
            <InsightPanel
              inferenceId="inf_0123456789abcdef"
              screening={null}
              modelAvailable
              status={readyStatus()}
              statusError={false}
              pipelineStale={false}
              inferenceStale={false}
              onPipelineConflict={() => {}}
              onStaleConflict={() => {}}
            />
          </main>
        </EvidenceDrawerProvider>
      </I18nProvider>,
    );
    await screen.findByTestId("answer-renderer");
    const results = await axe.run(container, AXE_OPTIONS);
    expect(results.violations).toEqual([]);
  }, 15000);

  it("reports zero violations with the drawer open", async () => {
    stubAppFetch(insightGeneratedEn);
    const answer = parseAnswer(insightGeneratedEn);
    const { container } = render(
      <I18nProvider>
        <EvidenceDrawerProvider>
          <main>
            <AnswerRenderer answer={answer} answerKey="key-1" />
            <SourcesList answer={answer} answerKey="key-1" />
            <EvidenceDrawer />
          </main>
        </EvidenceDrawerProvider>
      </I18nProvider>,
    );
    fireEvent.click(screen.getByTestId("cite-chip-1"));
    await screen.findByTestId("evidence-drawer");
    const results = await axe.run(container, AXE_OPTIONS);
    expect(results.violations).toEqual([]);
  }, 15000);

  it("reports zero violations on fallback answers with badges", async () => {
    stubAppFetch(followupFallbackEn);
    const answer = parseAnswer(followupFallbackEn);
    const { container } = render(
      <I18nProvider>
        <EvidenceDrawerProvider>
          <main>
            <OutcomeBadge badges={badgesFor(answer)} texts={TEXTS_BODY.texts} />
            <AnswerRenderer answer={answer} answerKey="key-9" />
            <SourcesList answer={answer} answerKey="key-9" />
          </main>
        </EvidenceDrawerProvider>
      </I18nProvider>,
    );
    expect(await screen.findByTestId("outcome-badges")).toBeDefined();
    const results = await axe.run(container, AXE_OPTIONS);
    expect(results.violations).toEqual([]);
  }, 15000);
});
