import { describe, expect, it, vi } from "vitest";
import type { RecordingCanvasContext } from "./setup";

describe("jsdom shims (research F9)", () => {
  it("records ResizeObserver instances and fires their callback", () => {
    const callback = vi.fn();
    const el = document.createElement("div");
    const observer = new ResizeObserver(callback);
    observer.observe(el);
    const recorded = globalThis.__resizeObservers[globalThis.__resizeObservers.length - 1];
    expect(recorded?.observed).toEqual([el]);
    recorded?.trigger();
    expect(callback).toHaveBeenCalledTimes(1);
    observer.disconnect();
    expect(recorded?.disconnected).toBe(true);
  });

  it("returns one recording 2D context per canvas", () => {
    const canvas = document.createElement("canvas");
    const ctx = canvas.getContext("2d") as RecordingCanvasContext;
    expect(ctx).not.toBeNull();
    expect(canvas.getContext("2d")).toBe(ctx);
    ctx.setTransform(2, 0, 0, 2, 0, 0);
    ctx.clearRect(0, 0, 10, 10);
    ctx.globalAlpha = 0.5;
    expect(ctx.__calls).toEqual([
      ["setTransform", [2, 0, 0, 2, 0, 0]],
      ["clearRect", [0, 0, 10, 10]],
    ]);
    expect(ctx.globalAlpha).toBe(0.5);
    expect(ctx.measureText("abc").width).toBeGreaterThan(0);
  });

  it("resolves Image.decode and provides matchMedia", async () => {
    await expect(new Image().decode()).resolves.toBeUndefined();
    const mq = window.matchMedia("(prefers-reduced-motion: reduce)");
    expect(mq.matches).toBe(false);
    expect(mq.media).toBe("(prefers-reduced-motion: reduce)");
    expect(() => mq.addEventListener("change", () => undefined)).not.toThrow();
  });
});
