import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, renderHook } from "@testing-library/react";
import { useConversation } from "./useConversation";
import type { ConversationResponse, QATurnResponse } from "./types";
import followupFallbackEn from "./__fixtures__/answers/followup_fallback_en.json";

/**
 * useConversation tests (Phase 15, D-24/D-27/D-30): per-language loading,
 * 200-immediate versus 202-poll submit, urgent_notice retention, poll stop,
 * two-step delete with the 409 path, and failed-turn retry. Fake timers
 * drive the 1 s `usePoll` cadence; fetch is stubbed per route.
 */

const INF = "inf_0123456789abcdef";
const CONV = "conv_1111111111111111";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

beforeEach(() => {
  vi.useFakeTimers();
});

function limits() {
  return { question_max_chars: 500, max_turns: 30 };
}

function conversationRow(over: Partial<ConversationResponse> = {}): ConversationResponse {
  return {
    conversation_id: CONV,
    inference_id: INF,
    language: "en",
    stale: false,
    turns: [],
    limits: limits(),
    ...over,
  } as ConversationResponse;
}

function turnRow(over: Partial<QATurnResponse> = {}): QATurnResponse {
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
    outcome: "fallback",
    answer: followupFallbackEn,
    error_code: null,
    error_message: null,
    synthetic: false,
    honesty_level: "SYNTHETIC-TESTED",
    created_at: "2026-10-22T00:00:00Z",
    finished_at: "2026-10-22T00:00:01Z",
    ...over,
  } as unknown as QATurnResponse;
}

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

interface FetchPlan {
  /** GET .../conversation?language= */
  conversation?: () => Response;
  /** POST .../followups */
  followup?: (body: Record<string, unknown>) => Response;
  /** GET /api/qa/{id} */
  qa?: (qaId: string) => Response;
  /** DELETE /api/conversations/{id} */
  deleteConversation?: () => Response;
}

function stubFetch(plan: FetchPlan) {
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
        return Promise.resolve(plan.conversation());
      }
      return Promise.reject(new Error(`unexpected fetch ${method} ${href}`));
    }),
  );
  return calls;
}

function flush() {
  return act(async () => {
    await Promise.resolve();
  });
}

describe("useConversation", () => {
  it("treats conversation_id null as an empty history", async () => {
    stubFetch({
      conversation: () => json({ ...conversationRow(), conversation_id: null }),
    });
    const { result } = renderHook(() => useConversation(INF, "en"));
    await flush();
    expect(result.current.loading).toBe(false);
    expect(result.current.turns).toEqual([]);
    expect(result.current.conversation?.conversation_id).toBeNull();
    expect(result.current.limits).toEqual({ question_max_chars: 500, max_turns: 30 });
    expect(result.current.locked).toBe(false);
  });

  it("renders a 200 terminal answer at once without polling", async () => {
    const completed = turnRow();
    const calls = stubFetch({
      conversation: () => json(conversationRow()),
      followup: () => json(completed),
    });
    const { result } = renderHook(() => useConversation(INF, "en"));
    await flush();
    await act(async () => {
      await result.current.submit("What should I do right now?", "next_steps");
    });
    expect(result.current.turns).toHaveLength(1);
    expect(result.current.turns[0].status).toBe("completed");
    expect(result.current.turns[0].answer).not.toBeNull();
    expect(result.current.locked).toBe(false);
    expect(calls.filter((call) => call.href.includes("/api/qa/"))).toHaveLength(0);
    expect(calls.find((call) => call.method === "POST")?.body).toMatchObject({
      question: "What should I do right now?",
      language: "en",
      suggested_key: "next_steps",
    });
  });

  it("polls a 202 turn every 1 s to completion and then stops", async () => {
    const queued = turnRow({ status: "queued", stage: "queued", answer: null, outcome: null });
    const running = turnRow({ status: "running", stage: "generating", answer: null, outcome: null });
    const completed = turnRow({ status: "completed", stage: null });
    let polls = 0;
    const calls = stubFetch({
      conversation: () => json(conversationRow()),
      followup: () => json(queued, 202),
      qa: () => {
        polls += 1;
        return json(polls < 2 ? running : completed);
      },
    });
    const { result } = renderHook(() => useConversation(INF, "en"));
    await flush();
    await act(async () => {
      await result.current.submit("What should I do right now?");
    });
    expect(result.current.turns).toHaveLength(1);
    expect(result.current.locked).toBe(true);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1000);
    });
    expect(polls).toBe(1);
    expect(result.current.turns[0].status).toBe("running");
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1000);
    });
    expect(polls).toBe(2);
    expect(result.current.turns[0].status).toBe("completed");
    expect(result.current.locked).toBe(false);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(5000);
    });
    expect(polls).toBe(2);
    expect(calls.filter((call) => call.href.includes("/api/qa/"))).toHaveLength(2);
  });

  it("keeps urgent_notice on the running turn until the completed answer replaces it", async () => {
    const queued = turnRow({
      status: "queued",
      stage: "queued",
      answer: null,
      outcome: null,
      urgent_notice: "If you have trouble breathing, call emergency services now.",
    });
    const completed = turnRow({ status: "completed", stage: null });
    stubFetch({
      conversation: () => json(conversationRow()),
      followup: () => json(queued, 202),
      qa: () => json(completed),
    });
    const { result } = renderHook(() => useConversation(INF, "en"));
    await flush();
    await act(async () => {
      await result.current.submit("I cannot breathe, what do I do?");
    });
    expect(result.current.turns[0].urgent_notice).toContain("emergency services");
    expect(result.current.turns[0].answer).toBeNull();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1000);
    });
    expect(result.current.turns[0].status).toBe("completed");
    expect(result.current.turns[0].answer).not.toBeNull();
  });

  it("adopts an in-flight turn found at load so its poll continues", async () => {
    const running = turnRow({ status: "running", stage: "generating", answer: null, outcome: null });
    const completed = turnRow({ status: "completed", stage: null });
    let polls = 0;
    stubFetch({
      conversation: () => json(conversationRow({ turns: [running] })),
      qa: () => {
        polls += 1;
        return json(completed);
      },
    });
    const { result } = renderHook(() => useConversation(INF, "en"));
    await flush();
    expect(result.current.locked).toBe(true);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1000);
    });
    expect(polls).toBe(1);
    expect(result.current.turns[0].status).toBe("completed");
  });

  it("needs a confirm before delete, then clears; 409 turn_in_progress shows an error", async () => {
    const calls = stubFetch({
      conversation: () => json(conversationRow({ turns: [turnRow()] })),
      deleteConversation: () =>
        json({ error: { code: "turn_in_progress", detail: "running." } }, 409),
    });
    const { result } = renderHook(() => useConversation(INF, "en"));
    await flush();
    expect(result.current.turns).toHaveLength(1);
    act(() => {
      result.current.requestDelete();
    });
    expect(result.current.deleteArmed).toBe(true);
    expect(calls.filter((call) => call.method === "DELETE")).toHaveLength(0);
    await act(async () => {
      await result.current.confirmDelete();
    });
    expect(calls.filter((call) => call.method === "DELETE")).toHaveLength(1);
    expect(result.current.deleteError?.code).toBe("turn_in_progress");
    expect(result.current.turns).toHaveLength(1);
  });

  it("clears the history after a confirmed delete", async () => {
    let deleted = false;
    stubFetch({
      conversation: () =>
        json(deleted ? { ...conversationRow(), conversation_id: null } : conversationRow({ turns: [turnRow()] })),
      deleteConversation: () => {
        deleted = true;
        return new Response(null, { status: 204 });
      },
    });
    const { result } = renderHook(() => useConversation(INF, "en"));
    await flush();
    act(() => {
      result.current.requestDelete();
    });
    await act(async () => {
      await result.current.confirmDelete();
    });
    expect(result.current.deleteArmed).toBe(false);
    expect(result.current.deleteError).toBeNull();
    expect(result.current.turns).toHaveLength(0);
  });

  it("resubmits a failed turn question as a new turn on retry", async () => {
    const failed = turnRow({
      qa_id: "qa_3333333333333333",
      status: "failed",
      answer: null,
      outcome: null,
      error_code: "llm_unavailable",
      error_message: "down.",
    });
    const fresh = turnRow({ qa_id: "qa_4444444444444444", turn_index: 1 });
    const calls = stubFetch({
      conversation: () => json(conversationRow({ turns: [failed] })),
      followup: () => json(fresh),
    });
    const { result } = renderHook(() => useConversation(INF, "en"));
    await flush();
    await act(async () => {
      await result.current.retry("qa_3333333333333333");
    });
    const posts = calls.filter((call) => call.method === "POST");
    expect(posts).toHaveLength(1);
    expect(posts[0].body).toMatchObject({ question: failed.question });
    expect(result.current.turns).toHaveLength(2);
  });

  it("surfaces 422 question_too_long as a submit error without polling", async () => {
    const calls = stubFetch({
      conversation: () => json(conversationRow()),
      followup: () => json({ error: { code: "question_too_long", detail: "too long." } }, 422),
    });
    const { result } = renderHook(() => useConversation(INF, "en"));
    await flush();
    await act(async () => {
      await result.current.submit("x".repeat(501));
    });
    expect(result.current.submitError?.code).toBe("question_too_long");
    expect(result.current.turns).toHaveLength(0);
    expect(calls.filter((call) => call.href.includes("/api/qa/"))).toHaveLength(0);
  });
});
