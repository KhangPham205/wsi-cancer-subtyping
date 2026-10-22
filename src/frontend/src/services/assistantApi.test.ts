import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "./api";
import {
  askFollowup,
  createInsight,
  deleteConversation,
  getAssistantStatus,
  getConversation,
  getConversationById,
  getEvidenceChunk,
  getInsight,
  getInsightForInference,
  getQATurn,
  getSuggestedQuestions,
} from "./assistantApi";
import type { AssistantStatus } from "../features/assistant/types";
import insightGeneratedEn from "../features/assistant/__fixtures__/answers/insight_generated_en.json";

function ok(body: unknown): Response {
  return new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
}

const SNAPSHOT = {
  schema_version: "assistant-status/1",
  enabled: true,
  lang: "en",
  can_generate: true,
  reasons: [],
  message: { key: "assistant.status.ready_warm", text: "Ready.", unverified: false, admin_hint: null },
} as unknown as AssistantStatus;

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("getAssistantStatus", () => {
  it("parses assistant-status/1 and requests the language", async () => {
    const fetchMock = vi.fn(() => Promise.resolve(ok(SNAPSHOT)));
    vi.stubGlobal("fetch", fetchMock);
    const snapshot = await getAssistantStatus("vi");
    expect(snapshot.schema_version).toBe("assistant-status/1");
    expect(fetchMock).toHaveBeenCalledOnce();
    const firstCall = fetchMock.mock.calls[0] as unknown[] | undefined;
    expect(firstCall).toBeDefined();
    expect(String(firstCall?.[0])).toContain("/api/assistant/status?lang=vi");
  });

  it("raises ApiError on 503 with the backend code", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() =>
        Promise.resolve(
          new Response(JSON.stringify({ error: { code: "llm_unavailable", detail: "Down." } }), {
            status: 503,
            headers: { "Content-Type": "application/json" },
          }),
        ),
      ),
    );
    const failure = await getAssistantStatus("en").catch((error: unknown) => error);
    expect(failure).toBeInstanceOf(ApiError);
    expect((failure as ApiError).code).toBe("llm_unavailable");
    expect((failure as ApiError).status).toBe(503);
  });

  it("rejects a wrong schema version", async () => {
    vi.stubGlobal("fetch", vi.fn(() => Promise.resolve(ok({ ...SNAPSHOT, schema_version: "assistant-status/9" }))));
    const failure = await getAssistantStatus("en").catch((unknown: unknown) => unknown);
    expect(failure).toBeInstanceOf(ApiError);
    expect((failure as ApiError).code).toBe("invalid_response");
  });
});

function insightRow(answer: unknown = insightGeneratedEn) {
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
    answer,
    error_code: null,
    error_message: null,
    synthetic: false,
    honesty_level: "TRAINED-ON-REAL",
    index_id: "idx_0123456789abcdef",
    is_current: true,
    stale: false,
    created_at: "2026-10-22T00:00:00Z",
    finished_at: "2026-10-22T00:00:01Z",
  };
}

describe("assistantApi insight helpers", () => {
  it("GETs the insight without generating and parses the answer", async () => {
    const fetchMock = vi.fn(() => Promise.resolve(ok(insightRow())));
    vi.stubGlobal("fetch", fetchMock);
    const row = await getInsightForInference("inf_0123456789abcdef", "en");
    expect(row.insight_id).toBe("ins_1111111111111111");
    expect(row.answer?.answer_id).toBe("ins_1111111111111111");
    const firstCall = fetchMock.mock.calls[0] as unknown[] | undefined;
    expect(String(firstCall?.[0])).toContain("/api/inference/inf_0123456789abcdef/insight?language=en");
  });

  it("drops raw fields from served answers", async () => {
    const dirty = { ...insightGeneratedEn, raw_output_text: "x", matched_excerpt: "y" };
    vi.stubGlobal("fetch", vi.fn(() => Promise.resolve(ok(insightRow(dirty)))));
    const row = await getInsight("ins_1111111111111111");
    expect(row.answer).not.toBeNull();
    expect(row.answer !== null && "raw_output_text" in row.answer).toBe(false);
  });

  it("throws invalid_answer on an unknown segment kind from the server", async () => {
    const dirty = structuredClone(insightGeneratedEn) as unknown as Record<string, unknown>;
    const blocks = dirty.blocks as Record<string, unknown>[];
    blocks[1] = { ...blocks[1], segments: [{ image: "https://example.com/x.png" }] };
    vi.stubGlobal("fetch", vi.fn(() => Promise.resolve(ok(insightRow(dirty)))));
    const failure = await getInsight("ins_1111111111111111").catch((error: unknown) => error);
    expect(failure).toBeInstanceOf(ApiError);
    expect((failure as ApiError).code).toBe("invalid_answer");
    expect((failure as ApiError).status).toBe(0);
  });

  it("POSTs once for Generate and guards ids before any fetch", async () => {
    const fetchMock = vi.fn(() => Promise.resolve(ok(insightRow())));
    vi.stubGlobal("fetch", fetchMock);
    await createInsight("inf_0123456789abcdef", "en");
    expect(fetchMock).toHaveBeenCalledOnce();
    const failure = await getInsightForInference("not-an-id", "en").catch((error: unknown) => error);
    expect(failure).toBeInstanceOf(ApiError);
    expect((failure as ApiError).code).toBe("invalid_id");
    expect(fetchMock).toHaveBeenCalledOnce();
  });
});

describe("assistantApi follow-up and conversation helpers", () => {
  function turnRow(answer: unknown = insightGeneratedEn) {
    return {
      qa_id: "qa_1111111111111111",
      conversation_id: "conv_1111111111111111",
      inference_id: "inf_0123456789abcdef",
      turn_index: 0,
      language: "en",
      question: "What should I do right now?",
      suggested_key: "next_steps",
      router_category: null,
      urgent_notice: null,
      status: "completed",
      stage: null,
      tokens_out: 12,
      job: null,
      outcome: "generated",
      answer,
      error_code: null,
      error_message: null,
      synthetic: false,
      honesty_level: "TRAINED-ON-REAL",
      created_at: "2026-10-22T00:00:00Z",
      finished_at: "2026-10-22T00:00:01Z",
    };
  }

  it("asks a follow-up and parses the turn answer", async () => {
    const fetchMock = vi.fn(() => Promise.resolve(ok(turnRow())));
    vi.stubGlobal("fetch", fetchMock);
    const turn = await askFollowup("inf_0123456789abcdef", {
      question: "What should I do right now?",
      language: "en",
      suggested_key: "next_steps",
    });
    expect(turn.qa_id).toBe("qa_1111111111111111");
    expect(turn.answer?.answer_id).toBe("ins_1111111111111111");
    expect(fetchMock).toHaveBeenCalledOnce();
  });

  it("polls one turn and guards the qa id", async () => {
    vi.stubGlobal("fetch", vi.fn(() => Promise.resolve(ok(turnRow()))));
    const turn = await getQATurn("qa_1111111111111111");
    expect(turn.status).toBe("completed");
    const failure = await getQATurn("qa_NOPE").catch((error: unknown) => error);
    expect((failure as ApiError).code).toBe("invalid_id");
  });

  it("loads conversations with parsed turns", async () => {
    const row = {
      conversation_id: "conv_1111111111111111",
      inference_id: "inf_0123456789abcdef",
      language: "en",
      stale: false,
      turns: [turnRow()],
      limits: { question_max_chars: 500, max_turns: 30 },
    };
    vi.stubGlobal("fetch", vi.fn(() => Promise.resolve(ok(row))));
    const conv = await getConversation("inf_0123456789abcdef", "en");
    expect(conv.turns).toHaveLength(1);
    expect(conv.turns[0].answer?.schema_version).toBe("answer/1.0");
    const byId = await getConversationById("conv_1111111111111111");
    expect(byId.conversation_id).toBe("conv_1111111111111111");
  });

  it("deletes a conversation with DELETE and guards the id", async () => {
    const fetchMock = vi.fn(() => Promise.resolve(new Response(null, { status: 204 })));
    vi.stubGlobal("fetch", fetchMock);
    await deleteConversation("conv_1111111111111111");
    expect(fetchMock).toHaveBeenCalledOnce();
    const deleteCall = fetchMock.mock.calls[0] as unknown[] | undefined;
    expect(deleteCall?.[1]).toMatchObject({ method: "DELETE" });
    const failure = await deleteConversation("bogus").catch((error: unknown) => error);
    expect((failure as ApiError).code).toBe("invalid_id");
  });

  it("lists suggested questions in API order", async () => {
    const rows = [
      { key: "next_steps", text: "What should I do right now?", unverified: false },
      { key: "tests", text: "What tests might the doctor recommend?", unverified: false },
    ];
    vi.stubGlobal("fetch", vi.fn(() => Promise.resolve(ok(rows))));
    const listed = await getSuggestedQuestions("en");
    expect(listed.map((entry) => entry.key)).toEqual(["next_steps", "tests"]);
  });

  it("fetches one evidence chunk for the lazy revoked check", async () => {
    const chunk = { index_id: "idx_0123456789abcdef", chunk_id: "chk_aaaaaaaaaaaaaaaa", source_status: "active", fixture: true };
    const fetchMock = vi.fn(() => Promise.resolve(ok(chunk)));
    vi.stubGlobal("fetch", fetchMock);
    const got = await getEvidenceChunk("idx_0123456789abcdef", "chk_aaaaaaaaaaaaaaaa", "en");
    expect(got.source_status).toBe("active");
    const chunkCall = fetchMock.mock.calls[0] as unknown[] | undefined;
    expect(String(chunkCall?.[0])).toContain("/api/evidence/idx_0123456789abcdef/chunks/chk_aaaaaaaaaaaaaaaa?lang=en");
  });
});
