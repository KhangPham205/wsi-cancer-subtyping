import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { I18nProvider, LANG_STORAGE_KEY } from "../../i18n";
import type { ScreeningResponse } from "../../services/api";
import { EvidenceDrawerProvider } from "./EvidenceDrawerContext";
import { QAChat, type QAChatProps } from "./QAChat";
import type { AssistantStatus, ConversationResponse, QATurnResponse } from "./types";
import followupCrisisEn from "./__fixtures__/answers/followup_crisis_en.json";
import followupFallbackEn from "./__fixtures__/answers/followup_fallback_en.json";
import followupRefusedDosageEn from "./__fixtures__/answers/followup_refused_dosage_en.json";
import followupRepairedEn from "./__fixtures__/answers/followup_repaired_en.json";
import followupUrgentEn from "./__fixtures__/answers/followup_urgent_en.json";
import insightGeneratedEn from "./__fixtures__/answers/insight_generated_en.json";

/**
 * QAChat tests (Phase 15, D-24..D-31): suggestion order plus fill,
 * 200-terminal versus 202-poll submit, urgent-first, badge precedence with
 * the rule expander, notices, the disabled matrix, stale read-only history,
 * the XR-07 pipeline-stale path, two-step delete and failed-turn retry.
 * Fetch is stubbed per route; fake timers drive the 1 s poll.
 */

const INF = "inf_0123456789abcdef";
const CONV = "conv_1111111111111111";

beforeEach(() => {
  window.localStorage.clear();
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.useRealTimers();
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
  "rule_messages.dose": "A sentence about medication amounts was removed for safety.",
  "qa.stateless_notice":
    "Each question is answered independently from the screening result and evidence; earlier answers are not used.",
  "qa.storage_notice": "Questions are stored on this machine.",
  "insight.heading": "AI Insight — what typically happens next",
};

function screening(over: Record<string, unknown> = {}): ScreeningResponse {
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
    ...over,
  } as ScreeningResponse;
}

function status(over: Partial<AssistantStatus> = {}): AssistantStatus {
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
    ...over,
  } as AssistantStatus;
}

function turnRow(over: Omit<Partial<QATurnResponse>, "answer"> & { answer?: unknown } = {}): QATurnResponse {
  const { answer, ...rest } = over;
  return {
    qa_id: "qa_2222222222222222",
    conversation_id: CONV,
    inference_id: INF,
    turn_index: 0,
    language: "en",
    question: "What should I do right now?",
    suggested_key: null,
    router_category: null,
    urgent_notice: null,
    status: "completed",
    stage: null,
    tokens_out: null,
    job: null,
    outcome: "generated",
    answer: (answer === undefined ? insightGeneratedEn : answer) as QATurnResponse["answer"],
    error_code: null,
    error_message: null,
    synthetic: false,
    honesty_level: "TRAINED-ON-REAL",
    created_at: "2026-10-22T00:00:00Z",
    finished_at: "2026-10-22T00:00:01Z",
    ...rest,
  } as unknown as QATurnResponse;
}

function conversationRow(over: Partial<ConversationResponse> = {}): ConversationResponse {
  return {
    conversation_id: CONV,
    inference_id: INF,
    language: "en",
    stale: false,
    turns: [],
    limits: { question_max_chars: 500, max_turns: 30 },
    ...over,
  } as ConversationResponse;
}

function json(body: unknown, responseStatus = 200) {
  return new Response(JSON.stringify(body), {
    status: responseStatus,
    headers: { "Content-Type": "application/json" },
  });
}

const SUGGESTED = [
  { key: "next_steps", text: "What should I do right now?", unverified: false },
  { key: "tests", text: "What tests might the doctor recommend?", unverified: false },
  { key: "reliability", text: "How reliable is this result?", unverified: false },
];

interface ChatPlan {
  conversation?: (lang: string) => Response;
  followup?: (body: Record<string, unknown>) => Response;
  qa?: (qaId: string) => Response;
  deleteConversation?: () => Response;
  suggested?: () => Response;
}

function stubChat(plan: ChatPlan) {
  const calls: { method: string; href: string; body?: unknown }[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn((url: unknown, init?: { method?: string; body?: string }) => {
      const href = String(url);
      const method = init?.method ?? "GET";
      let body: unknown;
      try {
        body = init?.body !== undefined ? (JSON.parse(init.body) as unknown) : undefined;
      } catch {
        body = undefined;
      }
      calls.push({ method, href, body });
      if (href.includes("/api/assistant/safety-texts")) {
        return Promise.resolve(
          json({ lang: "en", texts: TEXTS, unverified_keys: [] }),
        );
      }
      if (href.includes("/api/assistant/suggested-questions")) {
        return Promise.resolve(plan.suggested ? plan.suggested() : json(SUGGESTED));
      }
      if (method === "POST" && href.includes(`/api/inference/${INF}/followups`)) {
        if (!plan.followup) {
          return Promise.reject(new Error(`unexpected followup POST ${href}`));
        }
        return Promise.resolve(plan.followup((body ?? {}) as Record<string, unknown>));
      }
      if (method === "DELETE" && href.includes("/api/conversations/")) {
        if (!plan.deleteConversation) {
          return Promise.reject(new Error(`unexpected DELETE ${href}`));
        }
        return Promise.resolve(plan.deleteConversation());
      }
      if (method === "GET" && href.includes("/api/qa/")) {
        if (!plan.qa) {
          return Promise.reject(new Error(`unexpected qa GET ${href}`));
        }
        return Promise.resolve(plan.qa(href.split("/api/qa/")[1].split("?")[0]));
      }
      if (method === "GET" && href.includes(`/api/inference/${INF}/conversation`)) {
        if (!plan.conversation) {
          return Promise.reject(new Error(`unexpected conversation GET ${href}`));
        }
        const lang = href.includes("language=vi") ? "vi" : "en";
        return Promise.resolve(plan.conversation(lang));
      }
      return Promise.reject(new Error(`unexpected fetch ${method} ${href}`));
    }),
  );
  return calls;
}

function chatProps(over: Partial<QAChatProps> = {}): QAChatProps {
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

function renderChat(props: QAChatProps) {
  return render(
    <I18nProvider>
      <EvidenceDrawerProvider>
        <QAChat {...props} />
      </EvidenceDrawerProvider>
    </I18nProvider>,
  );
}

async function flush() {
  await act(async () => {
    await Promise.resolve();
  });
}

function askViaUi(question: string) {
  fireEvent.change(screen.getByTestId("qa-input"), { target: { value: question } });
  fireEvent.click(screen.getByTestId("qa-ask"));
}

describe("QAChat", () => {
  it("lists the paper questions first and renders cited answers", async () => {
    stubChat({
      conversation: () => json(conversationRow()),
      followup: () => json(turnRow()),
    });
    renderChat(chatProps());
    await flush();
    const buttons = Array.from(
      screen.getByTestId("suggested-questions").querySelectorAll("button"),
    );
    expect(buttons.map((button) => button.getAttribute("data-testid"))).toEqual([
      "suggested-next_steps",
      "suggested-tests",
      "suggested-reliability",
    ]);
    fireEvent.click(screen.getByTestId("suggested-next_steps"));
    fireEvent.click(screen.getByTestId("qa-ask"));
    await flush();
    expect(await screen.findByTestId("qa-turn-0")).toBeDefined();
    expect(screen.getByTestId("cite-chip-1")).toBeDefined();
  });

  it("sends suggested_key on fill and drops it on edit", async () => {
    const posts: Record<string, unknown>[] = [];
    stubChat({
      conversation: () => json(conversationRow()),
      followup: (body) => {
        posts.push(body);
        return json(turnRow({ qa_id: `qa_333333333333333${posts.length}`, turn_index: posts.length - 1 }));
      },
    });
    renderChat(chatProps());
    await flush();
    fireEvent.click(screen.getByTestId("suggested-tests"));
    fireEvent.click(screen.getByTestId("qa-ask"));
    await flush();
    expect(posts[0]).toMatchObject({ suggested_key: "tests" });
    fireEvent.change(screen.getByTestId("qa-input"), { target: { value: "Edited question?" } });
    fireEvent.click(screen.getByTestId("qa-ask"));
    await flush();
    expect(posts[1]).toMatchObject({ suggested_key: null });
  });

  it("renders a 200 router answer at once with Out of scope and no chips", async () => {
    stubChat({
      conversation: () => json(conversationRow()),
      followup: () =>
        json(turnRow({ outcome: "refused", answer: followupRefusedDosageEn })),
    });
    renderChat(chatProps());
    await flush();
    askViaUi("What dose should I take?");
    await flush();
    expect(await screen.findByTestId("outcome-badge-out_of_scope")).toBeDefined();
    expect(screen.queryByTestId("cite-chip-1")).toBeNull();
  });

  it("shows the emergency badge with the urgent callout first", async () => {
    stubChat({
      conversation: () => json(conversationRow()),
      followup: () =>
        json(turnRow({ outcome: "refused", answer: followupUrgentEn })),
    });
    renderChat(chatProps());
    await flush();
    askViaUi("I cannot breathe, what do I do?");
    await flush();
    expect(await screen.findByTestId("outcome-badge-emergency")).toBeDefined();
    const turn = screen.getByTestId("qa-turn-0");
    const firstCallout = turn.querySelector('[role="note"]');
    expect(firstCallout?.getAttribute("data-variant")).toBe("emergency");
  });

  it("shows 202 urgent_notice above the stage, then replaces it with the answer", async () => {
    // Fake timers: the 1 s poll advances deterministically; sync queries
    // replace findBy (which deadlocks under fake timers).
    vi.useFakeTimers();
    try {
      const queued = turnRow({
        status: "queued",
        stage: "queued",
        answer: null,
        outcome: null,
        urgent_notice: "If you have trouble breathing, call emergency services now.",
      });
      const completed = turnRow({ outcome: "refused", answer: followupUrgentEn });
      stubChat({
        conversation: () => json(conversationRow()),
        followup: () => json(queued, 202),
        qa: () => json(completed),
      });
      renderChat(chatProps());
      await flush();
      askViaUi("I cannot breathe, what do I do?");
      await flush();
      const notice = screen.getByTestId("qa-urgent-notice");
      expect(notice.textContent).toContain("emergency services");
      expect(notice.getAttribute("data-variant")).toBe("emergency");
      const stage = screen.getByTestId("qa-stage");
      expect(stage.getAttribute("aria-live")).toBe("polite");
      // The notice sits above the stage line in document order.
      expect(notice.compareDocumentPosition(stage) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
      await act(async () => {
        await vi.advanceTimersByTimeAsync(1000);
      });
      expect(screen.queryByTestId("qa-urgent-notice")).toBeNull();
      expect(screen.getByTestId("outcome-badge-emergency")).toBeDefined();
    } finally {
      vi.useRealTimers();
    }
  });

  it("renders the crisis badge above everything else", async () => {
    stubChat({
      conversation: () => json(conversationRow()),
      followup: () =>
        json(turnRow({ outcome: "refused", answer: followupCrisisEn })),
    });
    renderChat(chatProps());
    await flush();
    askViaUi("I want to hurt myself.");
    await flush();
    expect(await screen.findByTestId("outcome-badge-crisis")).toBeDefined();
  });

  it("polls every 1 s, locks the input while active, then unlocks", async () => {
    vi.useFakeTimers();
    try {
      const queued = turnRow({ status: "queued", stage: "queued", answer: null, outcome: null });
      const running = turnRow({ status: "running", stage: "generating", answer: null, outcome: null });
      const completed = turnRow();
      let polls = 0;
      stubChat({
        conversation: () => json(conversationRow()),
        followup: () => json(queued, 202),
        qa: () => {
          polls += 1;
          return json(polls < 2 ? running : completed);
        },
      });
      renderChat(chatProps());
      await flush();
      askViaUi("What should I do right now?");
      await flush();
      expect((screen.getByTestId("qa-ask") as HTMLButtonElement).disabled).toBe(true);
      await act(async () => {
        await vi.advanceTimersByTimeAsync(1000);
      });
      expect(polls).toBe(1);
      expect((screen.getByTestId("qa-ask") as HTMLButtonElement).disabled).toBe(true);
      await act(async () => {
        await vi.advanceTimersByTimeAsync(1000);
      });
      expect(polls).toBe(2);
      expect(screen.getByTestId("qa-turn-0")).toBeDefined();
      // The draft cleared on success, so Ask reads disabled (empty); a
      // fresh question proves the lock itself released.
      fireEvent.change(screen.getByTestId("qa-input"), { target: { value: "Another question?" } });
      expect((screen.getByTestId("qa-ask") as HTMLButtonElement).disabled).toBe(false);
    } finally {
      vi.useRealTimers();
    }
  });

  it("expands a repaired turn into rule messages without removed text", async () => {
    stubChat({
      conversation: () => json(conversationRow()),
      followup: () =>
        json(turnRow({ outcome: "repaired", answer: followupRepairedEn, question: "What dose should I take?" })),
    });
    renderChat(chatProps());
    await flush();
    askViaUi("What dose should I take?");
    await flush();
    expect(await screen.findByTestId("outcome-badge-safety_edited")).toBeDefined();
    // dose_replaced is not a backend rule_messages key, so the expander
    // falls back to the safety_edited description (never removed text).
    const rules = await screen.findByTestId("outcome-badge-rules");
    expect(rules.textContent).toContain("Removed text is never shown.");
    expect(screen.getByTestId("qa-turn-0").textContent).toContain("What dose should I take?");
  });

  it("renders a fallback turn with the standard response and no chips", async () => {
    stubChat({
      conversation: () => json(conversationRow()),
      followup: () =>
        json(turnRow({ outcome: "fallback", answer: followupFallbackEn })),
    });
    renderChat(chatProps());
    await flush();
    askViaUi("What is the rarest complication?");
    await flush();
    expect(await screen.findByTestId("outcome-badge-standard_response")).toBeDefined();
    expect(screen.queryByTestId("cite-chip-1")).toBeNull();
  });

  it("disables Ask at the turn limit with the limit line", async () => {
    stubChat({
      conversation: () =>
        json(
          conversationRow({
            turns: [turnRow()],
            limits: { question_max_chars: 500, max_turns: 1 },
          }),
        ),
      followup: () => json(turnRow()),
    });
    renderChat(chatProps());
    await flush();
    expect(await screen.findByTestId("qa-limit-reached")).toBeDefined();
    expect((screen.getByTestId("qa-ask") as HTMLButtonElement).disabled).toBe(true);
  });

  it("maps both 422 codes to inline messages", async () => {
    stubChat({
      conversation: () => json(conversationRow()),
      followup: () => json({ error: { code: "question_too_long", detail: "Too long." } }, 422),
    });
    renderChat(chatProps());
    await flush();
    fireEvent.change(screen.getByTestId("qa-input"), { target: { value: "x".repeat(10) } });
    fireEvent.click(screen.getByTestId("qa-ask"));
    await flush();
    expect((await screen.findByTestId("qa-submit-error")).textContent).toContain("Too long.");
  });

  it("maps question_empty to an inline message", async () => {
    stubChat({
      conversation: () => json(conversationRow()),
      followup: () => json({ error: { code: "question_empty", detail: "Empty." } }, 422),
    });
    renderChat(chatProps());
    await flush();
    // Bypass the empty gate with whitespace: the API sanitises to empty.
    fireEvent.change(screen.getByTestId("qa-input"), { target: { value: "   ?" } });
    fireEvent.click(screen.getByTestId("qa-ask"));
    await flush();
    expect((await screen.findByTestId("qa-submit-error")).textContent).toContain("Empty.");
  });

  it("switches history with the UI language", async () => {
    const seen: string[] = [];
    stubChat({
      conversation: (lang) => {
        seen.push(lang);
        return json(conversationRow({ language: lang as "en" | "vi" }));
      },
      followup: () => json(turnRow()),
    });
    // The provider reads the stored language at mount, so a switch means a
    // fresh mount with the new stored value (the chrome.test.tsx pattern).
    const first = renderChat(chatProps());
    await flush();
    first.unmount();
    cleanup();
    window.localStorage.setItem(LANG_STORAGE_KEY, "vi");
    renderChat(chatProps());
    await flush();
    expect(seen).toContain("vi");
  });

  it("needs a confirm before delete and surfaces turn_in_progress", async () => {
    const calls = stubChat({
      conversation: () => json(conversationRow({ turns: [turnRow()] })),
      followup: () => json(turnRow()),
      deleteConversation: () =>
        json({ error: { code: "turn_in_progress", detail: "Running." } }, 409),
    });
    renderChat(chatProps());
    await flush();
    expect(await screen.findByTestId("qa-turn-0")).toBeDefined();
    fireEvent.click(screen.getByTestId("qa-delete"));
    expect(calls.filter((call) => call.method === "DELETE")).toHaveLength(0);
    expect(screen.getByTestId("qa-delete-confirm")).toBeDefined();
    fireEvent.click(screen.getByTestId("qa-delete-confirm"));
    await flush();
    expect(await screen.findByTestId("qa-delete-error")).toBeDefined();
    expect(screen.getByTestId("qa-delete-error").textContent).toContain("turn_in_progress");
    expect(screen.getByTestId("qa-turn-0")).toBeDefined();
  });

  it("clears the history after a confirmed delete", async () => {
    let deleted = false;
    stubChat({
      conversation: () =>
        json(
          deleted
            ? { ...conversationRow(), conversation_id: null }
            : conversationRow({ turns: [turnRow()] }),
        ),
      followup: () => json(turnRow()),
      deleteConversation: () => {
        deleted = true;
        return new Response(null, { status: 204 });
      },
    });
    renderChat(chatProps());
    await flush();
    fireEvent.click(screen.getByTestId("qa-delete"));
    fireEvent.click(screen.getByTestId("qa-delete-confirm"));
    await flush();
    expect(await screen.findByTestId("qa-empty-history")).toBeDefined();
  });

  it("retries a failed turn with the same question as a new turn", async () => {
    const posts: Record<string, unknown>[] = [];
    const failed = turnRow({
      qa_id: "qa_3333333333333333",
      status: "failed",
      answer: null,
      outcome: null,
      error_code: "llm_unavailable",
      error_message: "Down.",
    });
    stubChat({
      conversation: () => json(conversationRow({ turns: [failed] })),
      followup: (body) => {
        posts.push(body);
        return json(turnRow({ qa_id: "qa_4444444444444444", turn_index: 1 }));
      },
    });
    renderChat(chatProps());
    await flush();
    fireEvent.click(await screen.findByTestId("qa-retry-0"));
    await flush();
    expect(posts).toHaveLength(1);
    expect(posts[0]).toMatchObject({ question: failed.question });
    expect(await screen.findByTestId("qa-turn-1")).toBeDefined();
  });

  it("prints both backend notices under the input", async () => {
    stubChat({ conversation: () => json(conversationRow()) });
    renderChat(chatProps());
    await flush();
    expect(screen.getByTestId("qa-stateless-notice").textContent).toContain(
      "answered independently",
    );
    expect(screen.getByTestId("qa-storage-notice").textContent).toContain("this machine");
  });

  it("disables asking for llm-offline, index-missing and synthetic-prod", async () => {
    stubChat({ conversation: () => json(conversationRow()) });
    const { unmount } = renderChat(
      chatProps({ status: status({ reasons: ["llm_unavailable"], can_generate: false }) }),
    );
    await flush();
    expect(await screen.findByTestId("assistant-disabled-reason")).toBeDefined();
    expect((screen.getByTestId("qa-ask") as HTMLButtonElement).disabled).toBe(true);
    unmount();
    cleanup();
    stubChat({ conversation: () => json(conversationRow()) });
    renderChat(
      chatProps({ status: status({ reasons: ["index_unavailable"], can_generate: false }) }),
    );
    await flush();
    expect(await screen.findByTestId("assistant-disabled-reason")).toBeDefined();
    expect((screen.getByTestId("qa-ask") as HTMLButtonElement).disabled).toBe(true);
    unmount();
    cleanup();
    stubChat({ conversation: () => json(conversationRow()) });
    renderChat(chatProps({ screening: screening({ synthetic: true, honesty_level: "SYNTHETIC-TESTED" }) }));
    await flush();
    expect(await screen.findByTestId("assistant-disabled-reason")).toBeDefined();
    expect((screen.getByTestId("qa-ask") as HTMLButtonElement).disabled).toBe(true);
  });

  it("keeps a stale inference read-only with delete allowed", async () => {
    stubChat({
      conversation: () => json(conversationRow({ turns: [turnRow()], stale: true })),
      followup: () => json(turnRow()),
      deleteConversation: () => new Response(null, { status: 204 }),
    });
    renderChat(chatProps({ inferenceStale: true }));
    await flush();
    // History stays readable, including the served router-terminal answer.
    expect(await screen.findByTestId("qa-turn-0")).toBeDefined();
    expect(screen.getByTestId("qa-stale-readonly")).toBeDefined();
    expect((screen.getByTestId("qa-ask") as HTMLButtonElement).disabled).toBe(true);
    // Delete stays allowed on a stale inference.
    fireEvent.click(screen.getByTestId("qa-delete"));
    expect(screen.getByTestId("qa-delete-confirm")).toBeDefined();
  });

  it("disables Ask after an observed pipeline-stale 409 and notifies the owner", async () => {
    const onPipelineConflict = vi.fn();
    stubChat({
      conversation: () => json(conversationRow({ turns: [turnRow()] })),
      followup: () =>
        json({ error: { code: "inference_pipeline_stale", detail: "Stale." } }, 409),
    });
    const { rerender } = renderChat(chatProps({ onPipelineConflict }));
    await flush();
    askViaUi("Will this need the model?");
    await flush();
    expect(onPipelineConflict).toHaveBeenCalledTimes(1);
    // The owner remembers the flag per inference_id (XR-07): Ask disables,
    // history and delete stay readable.
    rerender(
      <I18nProvider>
        <EvidenceDrawerProvider>
          <QAChat {...chatProps({ onPipelineConflict, pipelineStale: true })} />
        </EvidenceDrawerProvider>
      </I18nProvider>,
    );
    await flush();
    expect(await screen.findByTestId("assistant-disabled-reason")).toBeDefined();
    expect((screen.getByTestId("qa-ask") as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByTestId("qa-turn-0")).toBeDefined();
    expect(screen.getByTestId("qa-delete")).toBeDefined();
  });
});
