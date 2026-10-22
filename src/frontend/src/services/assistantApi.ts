import { ApiError, jsonOrThrow, postJson } from "./api";
import { assertAssistantId } from "../features/assistant/ids";
import { parseAnswer } from "../features/assistant/parseAnswer";
import type {
  Answer,
  AssistantStatus,
  ConversationResponse,
  EvidenceChunkResponse,
  InsightResponse,
  QATurnResponse,
  ReportCreateRequest,
  ReportInfo,
  SuggestedQuestion,
} from "../features/assistant/types";

/**
 * Fetch the `assistant-status/1` snapshot for one language (Phase 14, D-39).
 *
 * The route always answers 200 (even while disabled or degraded); a 503 here
 * is a contract violation and surfaces as an `ApiError` like any fetch
 * failure. Backend 503 *states* (unreachable model, missing index, …) arrive
 * as 200 snapshots and render as message text, never as fetch failures.
 */
export async function getAssistantStatus(lang: "en" | "vi"): Promise<AssistantStatus> {
  const snapshot = await jsonOrThrow<AssistantStatus>(
    await fetch(`/api/assistant/status?lang=${encodeURIComponent(lang)}`),
  );
  if (snapshot === null || typeof snapshot !== "object" || snapshot.schema_version !== "assistant-status/1") {
    throw new ApiError("Unexpected assistant status response.", "invalid_response", 200);
  }
  return snapshot;
}

/** One suggested follow-up question in API order (Phase 14, D-32). */
export async function getSuggestedQuestions(lang: "en" | "vi"): Promise<SuggestedQuestion[]> {
  const rows = await jsonOrThrow<unknown>(
    await fetch(`/api/assistant/suggested-questions?lang=${encodeURIComponent(lang)}`),
  );
  if (!Array.isArray(rows)) {
    throw new ApiError("Unexpected suggested-questions response.", "invalid_response", 200);
  }
  return rows.map((row) => {
    if (row === null || typeof row !== "object") {
      throw new ApiError("Unexpected suggested-questions response.", "invalid_response", 200);
    }
    const record = row as Record<string, unknown>;
    if (typeof record.key !== "string" || typeof record.text !== "string") {
      throw new ApiError("Unexpected suggested-questions response.", "invalid_response", 200);
    }
    return {
      key: record.key,
      text: record.text,
      unverified: record.unverified === true,
    };
  });
}

function parseAnswerField(value: unknown): Answer | null {
  if (value === null || value === undefined) {
    return null;
  }
  return parseAnswer(value);
}

function withParsedAnswer<T extends { answer: Answer | null }>(row: T, rawAnswer: unknown): T {
  return { ...row, answer: parseAnswerField(rawAnswer) };
}

function inferencePath(inferenceId: string, tail: string): string {
  assertAssistantId("inf", inferenceId);
  return `/api/inference/${encodeURIComponent(inferenceId)}/${tail}`;
}

/** Start insight generation for one inference (200 renders at once, 202 polls). */
export async function createInsight(inferenceId: string, language: "en" | "vi"): Promise<InsightResponse> {
  const row = await jsonOrThrow<InsightResponse>(
    await postJson(inferencePath(inferenceId, "insight"), { language }),
  );
  return withParsedAnswer(row, (row as unknown as Record<string, unknown>).answer);
}

/** Current-identity insight row for one inference and language; never generates. */
export async function getInsightForInference(
  inferenceId: string,
  language: "en" | "vi",
): Promise<InsightResponse> {
  const row = await jsonOrThrow<InsightResponse>(
    await fetch(`${inferencePath(inferenceId, "insight")}?language=${encodeURIComponent(language)}`),
  );
  return withParsedAnswer(row, (row as unknown as Record<string, unknown>).answer);
}

/** One insight row by id (the 202-poll target). */
export async function getInsight(insightId: string): Promise<InsightResponse> {
  assertAssistantId("ins", insightId);
  const row = await jsonOrThrow<InsightResponse>(
    await fetch(`/api/insights/${encodeURIComponent(insightId)}`),
  );
  return withParsedAnswer(row, (row as unknown as Record<string, unknown>).answer);
}

export interface AskFollowupRequest {
  question: string;
  language: "en" | "vi";
  suggested_key?: string | null;
}

/** Ask a follow-up question (200 terminal/cached, 202 polls `GET /qa/{qa_id}`). */
export async function askFollowup(inferenceId: string, request: AskFollowupRequest): Promise<QATurnResponse> {
  const row = await jsonOrThrow<QATurnResponse>(
    await postJson(inferencePath(inferenceId, "followups"), {
      question: request.question,
      language: request.language,
      suggested_key: request.suggested_key ?? null,
    }),
  );
  return withParsedAnswer(row, (row as unknown as Record<string, unknown>).answer);
}

/** One Q&A turn by id (the 202-poll target). */
export async function getQATurn(qaId: string): Promise<QATurnResponse> {
  assertAssistantId("qa", qaId);
  const row = await jsonOrThrow<QATurnResponse>(await fetch(`/api/qa/${encodeURIComponent(qaId)}`));
  return withParsedAnswer(row, (row as unknown as Record<string, unknown>).answer);
}

function withParsedTurns(row: ConversationResponse): ConversationResponse {
  return {
    ...row,
    turns: row.turns.map((turn) => withParsedAnswer(turn, turn.answer as unknown)),
  };
}

/** Conversation for one inference and language (`conversation_id: null` means empty). */
export async function getConversation(
  inferenceId: string,
  language: "en" | "vi",
): Promise<ConversationResponse> {
  const row = await jsonOrThrow<ConversationResponse>(
    await fetch(`${inferencePath(inferenceId, "conversation")}?language=${encodeURIComponent(language)}`),
  );
  return withParsedTurns(row);
}

/** Conversation by id. */
export async function getConversationById(conversationId: string): Promise<ConversationResponse> {
  assertAssistantId("conv", conversationId);
  const row = await jsonOrThrow<ConversationResponse>(
    await fetch(`/api/conversations/${encodeURIComponent(conversationId)}`),
  );
  return withParsedTurns(row);
}

/** Delete a conversation (two-step inline confirm in the UI, never `window.confirm`). */
export async function deleteConversation(conversationId: string): Promise<void> {
  assertAssistantId("conv", conversationId);
  const resp = await fetch(`/api/conversations/${encodeURIComponent(conversationId)}`, {
    method: "DELETE",
  });
  if (!resp.ok) {
    await jsonOrThrow(resp);
  }
}

/**
 * Licence-aware evidence chunk for the drawer's lazy revoked check.
 * A failure (including the fixture-mode 404) is non-blocking and silent at
 * the call site; this helper only performs the fetch.
 */
export async function getEvidenceChunk(
  indexId: string,
  chunkId: string,
  lang: "en" | "vi",
): Promise<EvidenceChunkResponse> {
  assertAssistantId("idx", indexId);
  assertAssistantId("chk", chunkId);
  return jsonOrThrow(
    await fetch(
      `/api/evidence/${encodeURIComponent(indexId)}/chunks/${encodeURIComponent(chunkId)}?lang=${encodeURIComponent(lang)}`,
    ),
  );
}

/** Create an AI Screening Support Report (202 with a job, 200 when completed). */
export async function createReport(
  inferenceId: string,
  request: ReportCreateRequest,
): Promise<ReportInfo> {
  assertAssistantId("inf", inferenceId);
  return jsonOrThrow<ReportInfo>(
    await postJson(inferencePath(inferenceId, "reports"), {
      language: request.language,
      insight_id: request.insight_id ?? null,
      qa_ids: request.qa_ids ?? null,
    }),
  );
}

/** One report row by id (the create-poll target). */
export async function getReport(reportId: string): Promise<ReportInfo> {
  assertAssistantId("rep", reportId);
  return jsonOrThrow<ReportInfo>(
    await fetch(`/api/reports/${encodeURIComponent(reportId)}`),
  );
}

/** Newest-first report history for one inference. */
export async function listReports(
  inferenceId: string,
  language?: "en" | "vi",
): Promise<ReportInfo[]> {
  const rows = await jsonOrThrow<unknown>(
    await fetch(
      `${inferencePath(inferenceId, "reports")}${language === undefined ? "" : `?lang=${encodeURIComponent(language)}`}`,
    ),
  );
  if (!Array.isArray(rows)) {
    throw new ApiError("Unexpected reports response.", "invalid_response", 200);
  }
  return rows as ReportInfo[];
}

/** Delete a report (two-step inline confirm in the UI, never `window.confirm`). */
export async function deleteReport(reportId: string): Promise<void> {
  assertAssistantId("rep", reportId);
  const resp = await fetch(`/api/reports/${encodeURIComponent(reportId)}`, {
    method: "DELETE",
  });
  if (!resp.ok) {
    await jsonOrThrow(resp);
  }
}
