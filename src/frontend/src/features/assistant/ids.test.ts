import { describe, expect, it, vi } from "vitest";
import { ApiError } from "../../services/api";
import { ID_PATTERNS, assertAssistantId } from "./ids";

describe("ID_PATTERNS", () => {
  it("matches caret-prefix underscore 16-lower-hex dollars for every kind", () => {
    for (const [kind, pattern] of Object.entries(ID_PATTERNS)) {
      const prefix = kind === "chk" ? "chk" : kind;
      expect(pattern.test(`${prefix}_0123456789abcdef`)).toBe(true);
    }
  });

  it("rejects bad ids without any fetch", () => {
    const fetchMock = vi.fn(() => Promise.reject(new Error("fetch must not run")));
    vi.stubGlobal("fetch", fetchMock);
    const bad = ["", "inf_", "INF_0123456789abcdef", "inf_0123456789ABCDEF", "inf_0123456789abcde", "inf_0123456789abcdef0", "../etc/passwd", "inf_0123456789abcde!"];
    for (const kind of Object.keys(ID_PATTERNS)) {
      for (const id of bad) {
        const failure = (() => {
          try {
            assertAssistantId(kind as never, id);
            return null;
          } catch (error: unknown) {
            return error;
          }
        })();
        expect(failure).toBeInstanceOf(ApiError);
        expect((failure as ApiError).code).toBe("invalid_id");
        expect((failure as ApiError).status).toBe(0);
      }
    }
    expect(fetchMock).not.toHaveBeenCalled();
    vi.unstubAllGlobals();
  });

  it("returns valid ids unchanged", () => {
    expect(assertAssistantId("inf", "inf_0123456789abcdef")).toBe("inf_0123456789abcdef");
    expect(assertAssistantId("rep", "rep_ffffffffffffffff")).toBe("rep_ffffffffffffffff");
  });
});
