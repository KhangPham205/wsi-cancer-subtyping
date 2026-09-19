import { describe, expect, it, vi, beforeEach } from "vitest";
import { ApiError, buildDziUrl, fetchSlides } from "./api";

describe("api", () => {
  describe("buildDziUrl", () => {
    it("builds a DZI URL under /api", () => {
      expect(buildDziUrl("slide_abc")).toBe("/api/slides/slide_abc/slide.dzi");
    });
    it("encodes the slide id", () => {
      expect(buildDziUrl("slide_a/b")).toBe("/api/slides/slide_a%2Fb/slide.dzi");
    });
  });

  describe("fetchSlides", () => {
    beforeEach(() => vi.restoreAllMocks());

    it("returns slides on 200", async () => {
      vi.stubGlobal(
        "fetch",
        vi.fn().mockResolvedValue({
          ok: true,
          status: 200,
          json: async () => [
            { slide_id: "slide_1", display_name: "a", file_size_bytes: 10, status: "ready" },
          ],
        }),
      );
      const slides = await fetchSlides();
      expect(slides).toHaveLength(1);
      expect(slides[0].slide_id).toBe("slide_1");
    });

    it("throws ApiError on non-ok with structured body", async () => {
      vi.stubGlobal(
        "fetch",
        vi.fn().mockResolvedValue({
          ok: false,
          status: 404,
          json: async () => ({ error: { code: "slide_not_found", detail: "Unknown." } }),
        }),
      );
      await expect(fetchSlides()).rejects.toThrow(ApiError);
    });
  });
});
