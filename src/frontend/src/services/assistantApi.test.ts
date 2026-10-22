import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "./api";
import { getAssistantStatus } from "./assistantApi";
import type { AssistantStatus } from "../features/assistant/types";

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
