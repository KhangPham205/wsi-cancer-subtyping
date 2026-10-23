import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import axe from "axe-core";
import { I18nProvider } from "../../i18n";
import { EvidenceDrawerProvider } from "./EvidenceDrawerContext";
import { QAChat, type QAChatProps } from "./QAChat";
import type { AssistantStatus, ConversationResponse, QATurnResponse } from "./types";
import followupFallbackEn from "./__fixtures__/answers/followup_fallback_en.json";
import followupRepairedEn from "./__fixtures__/answers/followup_repaired_en.json";

/**
 * Chat accessibility gate (Phase 15, D-66): scoped axe scans over the
 * rendered chat states — suggestions, a repaired turn with the rule
 * details expander, a fallback turn, history with the delete confirm —
 * report zero violations with the color-contrast rule off (contrast is
 * token-measured, not computed).
 */
const AXE_OPTIONS = { rules: { "color-contrast": { enabled: false } } };

const INF = "inf_0123456789abcdef";
const CONV = "conv_1111111111111111";

beforeEach(() => {
  window.localStorage.clear();
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.localStorage.clear();
});

const TEXTS = {
  "badges.safety_edited.label": "Safety-edited",
  "badges.safety_edited.description": "The safety filter edited the wording. Removed text is never shown.",
  "badges.standard_response.label": "Standard response",
  "badges.standard_response.description": "Answered from retrieved evidence without model generation.",
  "badges.out_of_scope.label": "Out of scope",
  "badges.out_of_scope.description": "This question is outside what the assistant can answer.",
  "badges.emergency.label": "Emergency",
  "badges.emergency.description": "This may be urgent — seek care promptly.",
  "badges.crisis.label": "Crisis",
  "badges.crisis.description": "You deserve support — contact emergency services or a crisis helpline now.",
  "badges.synthetic.label": "Synthetic",
  "badges.synthetic.description": "Produced with test doubles — not a real prediction.",
  "qa.stateless_notice":
    "Each question is answered independently from the screening result and evidence; earlier answers are not used.",
  "qa.storage_notice": "Questions are stored on this machine.",
  "insight.heading": "AI Insight — what typically happens next",
};

function turnRow(over: Omit<Partial<QATurnResponse>, "answer"> & { answer?: unknown } = {}): QATurnResponse {
  const { answer, ...rest } = over;
  return {
    qa_id: "qa_2222222222222222",
    conversation_id: CONV,
    inference_id: INF,
    turn_index: 0,
    language: "en",
    question: "What dose should I take?",
    suggested_key: null,
    router_category: null,
    urgent_notice: null,
    status: "completed",
    stage: null,
    tokens_out: null,
    job: null,
    outcome: "repaired",
    answer: (answer === undefined ? followupRepairedEn : answer) as QATurnResponse["answer"],
    error_code: null,
    error_message: null,
    synthetic: false,
    honesty_level: "SYNTHETIC-TESTED",
    created_at: "2026-10-22T00:00:00Z",
    finished_at: "2026-10-22T00:00:01Z",
    ...rest,
  } as unknown as QATurnResponse;
}

function stubChat() {
  const repaired = turnRow();
  const fallback = turnRow({
    qa_id: "qa_5555555555555555",
    turn_index: 1,
    question: "What is the rarest complication?",
    outcome: "fallback",
    answer: followupFallbackEn,
  });
  vi.stubGlobal(
    "fetch",
    vi.fn((url: unknown) => {
      const href = String(url);
      if (href.includes("/api/assistant/safety-texts")) {
        return Promise.resolve(
          new Response(JSON.stringify({ lang: "en", texts: TEXTS, unverified_keys: [] }), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          }),
        );
      }
      if (href.includes("/api/assistant/suggested-questions")) {
        return Promise.resolve(
          new Response(
            JSON.stringify([
              { key: "next_steps", text: "What should I do right now?", unverified: false },
              { key: "tests", text: "What tests might the doctor recommend?", unverified: false },
            ]),
            { status: 200, headers: { "Content-Type": "application/json" } },
          ),
        );
      }
      if (href.includes(`/api/inference/${INF}/conversation`)) {
        const body: ConversationResponse = {
          conversation_id: CONV,
          inference_id: INF,
          language: "en",
          stale: false,
          turns: [repaired, fallback],
          limits: { question_max_chars: 500, max_turns: 30 },
        };
        return Promise.resolve(
          new Response(JSON.stringify(body), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          }),
        );
      }
      return Promise.reject(new Error(`unexpected fetch ${href}`));
    }),
  );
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

function renderChat() {
  const props: QAChatProps = {
    inferenceId: INF,
    screening: null,
    modelAvailable: true,
    status: readyStatus(),
    statusError: false,
    pipelineStale: false,
    inferenceStale: false,
    onPipelineConflict: () => {},
    onStaleConflict: () => {},
  };
  return render(
    <I18nProvider>
      <EvidenceDrawerProvider>
        <main>
          <QAChat {...props} />
        </main>
      </EvidenceDrawerProvider>
    </I18nProvider>,
  );
}

describe("chat a11y", () => {
  it("reports zero violations on the chat with suggestions and badges", async () => {
    stubChat();
    const { container } = renderChat();
    await screen.findByTestId("qa-turn-1");
    await screen.findByTestId("suggested-questions");
    const results = await axe.run(container, AXE_OPTIONS);
    expect(results.violations).toEqual([]);
  }, 15000);

  it("reports zero violations with the rule expander open", async () => {
    stubChat();
    const { container } = renderChat();
    await screen.findByTestId("outcome-badge-rules");
    const details = screen.getByTestId("outcome-badge-rules") as HTMLDetailsElement;
    fireEvent.click(details.querySelector("summary") as HTMLElement);
    const results = await axe.run(container, AXE_OPTIONS);
    expect(results.violations).toEqual([]);
  }, 15000);

  it("reports zero violations with the delete confirm visible", async () => {
    stubChat();
    const { container } = renderChat();
    await screen.findByTestId("qa-turn-1");
    fireEvent.click(screen.getByTestId("qa-delete"));
    await screen.findByTestId("qa-delete-confirm");
    const results = await axe.run(container, AXE_OPTIONS);
    expect(results.violations).toEqual([]);
  }, 15000);
});
