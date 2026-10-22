import { ApiError, jsonOrThrow } from "./api";
import type { AssistantStatus } from "../features/assistant/types";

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
