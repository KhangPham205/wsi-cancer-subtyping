import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, render, screen, waitFor } from "@testing-library/react";
import type { PatchRecordSummary } from "../../services/api";
import type { HeatmapGrid } from "./heatmapLayer";
import type { RecordingCanvasContext } from "../../test/setup";

type Handler = (event?: unknown) => void;

interface Rect {
  x: number;
  y: number;
  width: number;
  height: number;
}

// The mock viewer and its spies live in a hoisted holder so the vi.mock factory and the tests share them.
// Viewport units equal level-0 pixels (scale 1, no offset), so every conversion is the identity and a test can
// reason about coordinates directly.
const mock = vi.hoisted(() => {
  const destroyMock = vi.fn();
  const state = {
    itemCount: 0,
    rotation: 0,
    contentSize: { x: 1000, y: 1000 },
    bounds: { x: 0, y: 0, width: 1000, height: 1000 } as { x: number; y: number; width: number; height: number },
    viewer: null as null | ReturnType<typeof createViewer>,
  };

  function createViewer() {
    const handlers = new Map<string, Set<Handler>>();
    const once = new Map<string, Set<Handler>>();
    const add = (map: Map<string, Set<Handler>>, name: string, fn: Handler) => {
      if (!map.has(name)) map.set(name, new Set());
      map.get(name)?.add(fn);
    };
    const tiled = {
      getContentSize: () => state.contentSize,
      imageToViewportRectangle: (r: unknown) => r,
      viewportToImageRectangle: (r: unknown) => r,
      imageToViewportCoordinates: (x: number | { x: number; y: number }, y?: number) =>
        typeof x === "number" ? { x, y: y as number } : x,
      viewportToImageCoordinates: (p: { x: number; y: number }) => p,
    };
    const viewport = {
      getZoom: () => 1,
      pointFromPixel: (p: unknown) => p,
      pixelFromPoint: vi.fn((p: unknown, _current?: boolean) => p),
      getBounds: vi.fn((_current?: boolean) => state.bounds),
      getRotation: () => state.rotation,
      fitBounds: vi.fn(),
      update: vi.fn(() => false),
    };
    const viewer = {
      addHandler: vi.fn((name: string, fn: Handler) => add(handlers, name, fn)),
      removeHandler: vi.fn((name: string, fn: Handler) => {
        handlers.get(name)?.delete(fn);
        once.get(name)?.delete(fn);
      }),
      addOnceHandler: vi.fn((name: string, fn: Handler) => add(once, name, fn)),
      open: vi.fn(),
      close: vi.fn(),
      destroy: destroyMock,
      addOverlay: vi.fn(),
      removeOverlay: vi.fn(),
      clearOverlays: vi.fn(),
      viewport,
      world: { getItemCount: () => state.itemCount, getItemAt: () => tiled },
      /** Raise an OSD event: persistent handlers first, then one-shot handlers (which are dropped). */
      fire(name: string, event?: unknown) {
        for (const fn of [...(handlers.get(name) ?? [])]) fn(event);
        const pending = [...(once.get(name) ?? [])];
        once.get(name)?.clear();
        for (const fn of pending) fn(event);
      },
    };
    return viewer;
  }

  return { destroyMock, state, createViewer };
});

const destroyMock = mock.destroyMock;

vi.mock("openseadragon", () => {
  const makeViewer = () => {
    const viewer = mock.createViewer();
    mock.state.viewer = viewer;
    return viewer;
  };
  const OSD = makeViewer as unknown as {
    (cfg: unknown): ReturnType<typeof makeViewer>;
    Point: new (x: number, y: number) => { x: number; y: number };
    Rect: new (x: number, y: number, width: number, height: number) => Rect;
    Placement: Record<string, string>;
  };
  (OSD as { Point: unknown }).Point = class {
    x: number;
    y: number;
    constructor(x: number, y: number) {
      this.x = x;
      this.y = y;
    }
  };
  (OSD as { Rect: unknown }).Rect = class {
    x: number;
    y: number;
    width: number;
    height: number;
    constructor(x: number, y: number, width: number, height: number) {
      this.x = x;
      this.y = y;
      this.width = width;
      this.height = height;
    }
  };
  OSD.Placement = { TOP_LEFT: "TOP_LEFT" };
  return { default: OSD };
});

const { WSIViewer } = await import("./WSIViewer");

function viewer() {
  const v = mock.state.viewer;
  if (!v) throw new Error("the viewer was not created");
  return v;
}

function overlayContext(): RecordingCanvasContext {
  const canvas = screen.getByTestId("wsi-overlay") as HTMLCanvasElement;
  return canvas.getContext("2d") as RecordingCanvasContext;
}

function calls(ctx: RecordingCanvasContext, name: string) {
  return ctx.__calls.filter(([n]) => n === name);
}

/** Gives the overlay canvas a CSS size through the container ResizeObserver, as the browser does (jsdom reports 0 x 0). */
function sizeOverlay(width: number, height: number) {
  const container = screen.getByTestId("wsi-canvas");
  const observer = globalThis.__resizeObservers.find((o) => o.observed.includes(container));
  if (!observer) throw new Error("the container ResizeObserver was not created");
  act(() =>
    observer.trigger([{ target: container, contentRect: { width, height } } as unknown as ResizeObserverEntry]),
  );
}

function patch(x: number, y: number, size = 10): PatchRecordSummary {
  return {
    patch_id: `${x}-${y}`,
    x_level0: x,
    y_level0: y,
    width_level0: size,
    height_level0: size,
    accepted: true,
  } as PatchRecordSummary;
}

/** `count` accepted 9 px patches on a 100-per-row grid; every one lies inside the 1000 x 1000 level-0 view. */
function gridPatches(count: number): PatchRecordSummary[] {
  const out: PatchRecordSummary[] = [];
  for (let i = 0; i < count; i++) {
    out.push(patch((i % 100) * 10, Math.floor(i / 100) * 10, 9));
  }
  return out;
}

/** A 10 x 10 cell grid of 100 px cells over the 1000 x 1000 level-0 slide. */
const GRID: HeatmapGrid = {
  origin_x: 0,
  origin_y: 0,
  cell_w: 100,
  cell_h: 100,
  cols: 10,
  rows: 10,
  level0_width: 1000,
  level0_height: 1000,
  footprint_w: 100,
  footprint_h: 100,
  overlap: false,
};

/** A decoded 1 px/cell heatmap stand-in of the given size (a canvas has numeric width and height). */
function heatmapImage(cols = GRID.cols, rows = GRID.rows): HTMLCanvasElement {
  const canvas = document.createElement("canvas");
  canvas.width = cols;
  canvas.height = rows;
  return canvas;
}

const CAPTION = "Attention shows where the model looked, not where the disease is.";

function heatmapProp(overrides: Record<string, unknown> = {}) {
  return { image: heatmapImage(), grid: GRID, opacity: 0.5, caption: CAPTION, ...overrides };
}

interface PerfRecorder {
  frames: number[];
  tileOnlyFrames: number[];
  overlay: number[];
  t0_source: string;
}

function installPerf(): PerfRecorder {
  const perf: PerfRecorder = { frames: [], tileOnlyFrames: [], overlay: [], t0_source: "" };
  (window as unknown as { __WSI_PERF__?: PerfRecorder }).__WSI_PERF__ = perf;
  return perf;
}

describe("WSIViewer", () => {
  beforeEach(() => {
    destroyMock.mockClear();
    mock.state.itemCount = 0;
    mock.state.rotation = 0;
    mock.state.bounds = { x: 0, y: 0, width: 1000, height: 1000 };
    mock.state.viewer = null;
    globalThis.__resizeObservers.length = 0;
    delete (window as { __WSI_PERF__?: unknown }).__WSI_PERF__;
  });

  it("renders an idle state with no slide", () => {
    render(<WSIViewer slideId={null} />);
    expect(screen.getByTestId("wsi-viewer")).toBeInTheDocument();
  });

  it("creates and destroys the OpenSeadragon viewer on unmount", () => {
    const { unmount } = render(<WSIViewer slideId={null} />);
    unmount();
    expect(destroyMock).toHaveBeenCalledTimes(1);
  });

  it("redraws on update-viewport using current=true", () => {
    mock.state.itemCount = 1;
    const first = { x: 100, y: 100, width: 50, height: 40 };
    const second = { x: 300, y: 200, width: 60, height: 70 };
    const { rerender } = render(<WSIViewer slideId="s1" roi={first} />);
    const ctx = overlayContext();

    // A prop change with no viewport event: the next frame must draw the new prop, not the first-render closure.
    rerender(<WSIViewer slideId="s1" roi={second} />);
    ctx.__calls.length = 0;
    viewer().viewport.getBounds.mockClear();
    viewer().viewport.pixelFromPoint.mockClear();

    act(() => viewer().fire("update-viewport"));

    const strokes = calls(ctx, "strokeRect");
    expect(strokes).toHaveLength(1);
    expect(strokes[0][1]).toEqual([second.x, second.y, second.width, second.height]);
    const pixelCalls = viewer().viewport.pixelFromPoint.mock.calls;
    expect(pixelCalls.length).toBeGreaterThan(0);
    expect(pixelCalls.every(([, current]) => current === true)).toBe(true);
  });

  it("canvas sized with devicePixelRatio", () => {
    const original = window.devicePixelRatio;
    Object.defineProperty(window, "devicePixelRatio", { value: 2, configurable: true });
    try {
      render(<WSIViewer slideId={null} />);
      const canvas = screen.getByTestId("wsi-overlay") as HTMLCanvasElement;
      const container = screen.getByTestId("wsi-canvas");
      const observer = globalThis.__resizeObservers.find((o) => o.observed.includes(container));
      expect(observer).toBeDefined();

      act(() =>
        observer?.trigger([
          { target: container, contentRect: { width: 400, height: 300 } } as unknown as ResizeObserverEntry,
        ]),
      );

      expect(canvas.width).toBe(800);
      expect(canvas.height).toBe(600);
      const transforms = calls(overlayContext(), "setTransform");
      expect(transforms[transforms.length - 1]?.[1]).toEqual([2, 0, 0, 2, 0, 0]);
    } finally {
      Object.defineProperty(window, "devicePixelRatio", { value: original, configurable: true });
    }
  });

  it("never calls clearOverlays; replaces only tissue overlay", () => {
    mock.state.itemCount = 1;
    const { rerender } = render(<WSIViewer slideId="s1" tissueOverlayUrl="http://x/a.png" />);
    const v = viewer();
    // The effect also reruns on viewer status changes, so count relative to the mount.
    const adds = () => v.addOverlay.mock.calls.length;
    const lastAdded = () => v.addOverlay.mock.calls[adds() - 1][0].element as HTMLElement;
    const mounted = adds();
    expect(mounted).toBeGreaterThan(0);
    const first = lastAdded();

    rerender(<WSIViewer slideId="s1" tissueOverlayUrl="http://x/b.png" />);
    expect(v.removeOverlay).toHaveBeenLastCalledWith(first);
    expect(adds()).toBe(mounted + 1);
    const second = lastAdded();
    expect(second).not.toBe(first);
    expect((second as HTMLImageElement).src).toBe("http://x/b.png");

    rerender(<WSIViewer slideId="s1" tissueOverlayUrl="http://x/c.png" />);
    expect(v.removeOverlay).toHaveBeenLastCalledWith(second);
    expect(adds()).toBe(mounted + 2);
    expect(v.clearOverlays).not.toHaveBeenCalled();
  });

  it("dense grid shows hint instead of silent truncation", () => {
    mock.state.itemCount = 1;
    const { rerender } = render(<WSIViewer slideId="s1" patchGrid={gridPatches(4001)} showPatchGrid />);
    const ctx = overlayContext();
    ctx.__calls.length = 0;
    viewer().viewport.getBounds.mockClear();
    act(() => viewer().fire("update-viewport"));
    expect(calls(ctx, "strokeRect")).toHaveLength(4000);
    expect(screen.getByTestId("viewer-grid-dense-hint")).toHaveTextContent("zoom in to see all patches");
    // The visible rect is read once per frame, with current = true.
    expect(viewer().viewport.getBounds.mock.calls.length).toBe(1);
    expect(viewer().viewport.getBounds.mock.calls[0][0]).toBe(true);

    // Exactly MAX_RENDER visible rects draw without a hint.
    rerender(<WSIViewer slideId="s1" patchGrid={gridPatches(4000)} showPatchGrid />);
    ctx.__calls.length = 0;
    act(() => viewer().fire("update-viewport"));
    expect(calls(ctx, "strokeRect")).toHaveLength(4000);
    expect(screen.queryByTestId("viewer-grid-dense-hint")).toBeNull();
  });

  it("culls patch rects outside the visible view", () => {
    mock.state.itemCount = 1;
    mock.state.bounds = { x: 0, y: 0, width: 100, height: 100 };
    const patches = [patch(10, 10), patch(500, 500), patch(90, 90), patch(100, 0)];
    render(<WSIViewer slideId="s1" patchGrid={patches} showPatchGrid />);
    const ctx = overlayContext();
    ctx.__calls.length = 0;
    act(() => viewer().fire("update-viewport"));
    const strokes = calls(ctx, "strokeRect").map(([, args]) => args);
    expect(strokes).toEqual([
      [10, 10, 10, 10],
      [90, 90, 10, 10],
    ]);
    expect(screen.queryByTestId("viewer-grid-dense-hint")).toBeNull();
  });

  it("perf hook records frame_main and overlay durations", () => {
    mock.state.itemCount = 1;
    const perf = installPerf();
    render(<WSIViewer slideId="s1" />);
    const v = viewer();
    const originalUpdate = v.viewport.update;

    act(() => v.fire("open"));
    expect(perf.t0_source).toBe("viewport.update");
    expect(v.viewport.update).not.toBe(originalUpdate);

    // A frame with a viewport change: update (t0) -> viewport-change -> update-viewport (t1).
    v.viewport.update();
    expect(originalUpdate).toHaveBeenCalledTimes(1);
    act(() => {
      v.fire("viewport-change");
      v.fire("update-viewport");
    });
    expect(perf.frames).toHaveLength(1);
    expect(perf.overlay).toHaveLength(1);
    expect(perf.tileOnlyFrames).toHaveLength(0);
    expect(perf.frames[0]).toBeGreaterThanOrEqual(0);

    // A tile-load-only frame: no viewport-change before update-viewport.
    v.viewport.update();
    act(() => v.fire("update-viewport"));
    expect(perf.frames).toHaveLength(1);
    expect(perf.tileOnlyFrames).toHaveLength(1);
    expect(perf.overlay).toHaveLength(2);
  });

  it("perf hook falls back to the viewport-change handler when the wrapper cannot be installed", () => {
    mock.state.itemCount = 1;
    const perf = installPerf();
    render(<WSIViewer slideId="s1" />);
    const v = viewer();
    Object.defineProperty(v.viewport, "update", { value: v.viewport.update, writable: false });

    act(() => v.fire("open"));
    expect(perf.t0_source).toBe("viewport-change");
    act(() => {
      v.fire("viewport-change");
      v.fire("update-viewport");
    });
    expect(perf.frames).toHaveLength(1);
  });

  it("does not wrap viewport.update without __WSI_PERF__", () => {
    mock.state.itemCount = 1;
    render(<WSIViewer slideId="s1" />);
    const v = viewer();
    const originalUpdate = v.viewport.update;
    act(() => v.fire("open"));
    expect(v.viewport.update).toBe(originalUpdate);
    act(() => v.fire("update-viewport"));
    expect((window as { __WSI_PERF__?: unknown }).__WSI_PERF__).toBeUndefined();
  });

  describe("heatmap layer", () => {
    it("draws heatmap sub-rect with smoothing off and globalAlpha", () => {
      mock.state.itemCount = 1;
      mock.state.bounds = { x: 200, y: 300, width: 400, height: 200 };
      const { rerender } = render(<WSIViewer slideId="s1" patchGrid={[patch(250, 350)]} showPatchGrid />);
      const ctx = overlayContext();
      const seen: Array<{ smoothing: boolean; alpha: number }> = [];
      const record = ctx.drawImage.bind(ctx);
      ctx.drawImage = ((...args: unknown[]) => {
        seen.push({ smoothing: ctx.imageSmoothingEnabled, alpha: ctx.globalAlpha });
        return (record as (...a: unknown[]) => void)(...args);
      }) as typeof ctx.drawImage;

      const image = heatmapImage();
      rerender(
        <WSIViewer
          slideId="s1"
          patchGrid={[patch(250, 350)]}
          showPatchGrid
          heatmap={heatmapProp({ image, opacity: 0.35 })}
        />,
      );
      ctx.__calls.length = 0;
      seen.length = 0;
      act(() => viewer().fire("update-viewport"));

      const draws = calls(ctx, "drawImage");
      expect(draws).toHaveLength(1);
      // View x 200..600, y 300..500 on 100 px cells: columns 2..5 (sx 2, sw 4), rows 3..4 (sy 3, sh 2).
      expect(draws[0][1]).toEqual([image, 2, 3, 4, 2, 200, 300, 400, 200]);
      expect(seen).toEqual([{ smoothing: false, alpha: 0.35 }]);
      expect(ctx.globalAlpha).toBe(1);
      // Draw order: the heatmap precedes the patch grid strokes.
      const names = ctx.__calls.map(([n]) => n);
      expect(names.indexOf("drawImage")).toBeLessThan(names.indexOf("strokeRect"));
      expect(viewer().addOverlay).not.toHaveBeenCalled();
    });

    it("heatmap caption shown whenever heatmap is set, absent otherwise", () => {
      mock.state.itemCount = 1;
      const { rerender } = render(<WSIViewer slideId="s1" />);
      expect(screen.queryByTestId("heatmap-caption")).toBeNull();
      expect(screen.queryByTestId("heatmap-synthetic-watermark")).toBeNull();

      rerender(<WSIViewer slideId="s1" heatmap={heatmapProp()} />);
      expect(screen.getByTestId("heatmap-caption")).toHaveTextContent(CAPTION);
      expect(screen.queryByTestId("heatmap-synthetic-watermark")).toBeNull();

      rerender(<WSIViewer slideId="s1" heatmap={heatmapProp({ synthetic: true, syntheticLabel: "Synthetic" })} />);
      expect(screen.getByTestId("heatmap-caption")).toHaveTextContent(CAPTION);
      expect(screen.getByTestId("heatmap-synthetic-watermark")).toHaveTextContent("Synthetic");

      rerender(<WSIViewer slideId="s1" heatmap={null} />);
      expect(screen.queryByTestId("heatmap-caption")).toBeNull();
    });

    it("rotated or mismatched heatmap is skipped with a HUD note", () => {
      mock.state.itemCount = 1;
      const warn = vi.spyOn(console, "warn").mockImplementation(() => undefined);
      try {
        const { rerender } = render(<WSIViewer slideId="s1" heatmap={heatmapProp()} />);
        const ctx = overlayContext();
        ctx.__calls.length = 0;
        act(() => viewer().fire("update-viewport"));
        expect(calls(ctx, "drawImage")).toHaveLength(1);
        expect(screen.queryByTestId("viewer-heatmap-note")).toBeNull();

        // Rotated view: nothing drawn, the rotation note is shown, the caption stays (R-19).
        mock.state.rotation = 90;
        ctx.__calls.length = 0;
        act(() => viewer().fire("update-viewport"));
        expect(calls(ctx, "drawImage")).toHaveLength(0);
        expect(screen.getByTestId("viewer-heatmap-note")).toHaveTextContent("Heatmap hidden while the view is rotated");
        expect(screen.getByTestId("heatmap-caption")).toBeInTheDocument();

        // Size mismatch: nothing drawn, the mismatch note is shown, one console.warn across frames.
        mock.state.rotation = 0;
        rerender(<WSIViewer slideId="s1" heatmap={heatmapProp({ image: heatmapImage(9, 10) })} />);
        ctx.__calls.length = 0;
        act(() => viewer().fire("update-viewport"));
        act(() => viewer().fire("update-viewport"));
        expect(calls(ctx, "drawImage")).toHaveLength(0);
        expect(screen.getByTestId("viewer-heatmap-note")).toHaveTextContent(
          "Heatmap size does not match the patch grid; not drawn",
        );
        expect(warn).toHaveBeenCalledTimes(1);

        // A valid heatmap again clears the note.
        rerender(<WSIViewer slideId="s1" heatmap={heatmapProp()} />);
        act(() => viewer().fire("update-viewport"));
        expect(screen.queryByTestId("viewer-heatmap-note")).toBeNull();
      } finally {
        warn.mockRestore();
      }
    });

    it("an image that throws on drawImage draws nothing and shows the image error", () => {
      mock.state.itemCount = 1;
      const { rerender } = render(<WSIViewer slideId="s1" />);
      const ctx = overlayContext();
      ctx.drawImage = (() => {
        throw new DOMException("broken", "InvalidStateError");
      }) as typeof ctx.drawImage;
      rerender(<WSIViewer slideId="s1" heatmap={heatmapProp()} />);
      act(() => viewer().fire("update-viewport"));
      expect(screen.getByTestId("viewer-heatmap-note")).toHaveTextContent("Heatmap image could not be loaded");
      expect(ctx.globalAlpha).toBe(1);
    });
  });

  describe("outlines, focus and hover", () => {
    const TIP = "Rank 1 of 256 · attention 0.0412";
    // The peak cell is column 5, row 5: level-0 x and y in [500, 600).
    const tooltipFor = (p: { x: number; y: number }) =>
      p.x >= 500 && p.x < 600 && p.y >= 500 && p.y < 600 ? TIP : null;

    /** Collect rAF callbacks so a test flushes the throttled pointer handler explicitly. */
    function stubRaf() {
      const queue = new Map<number, FrameRequestCallback>();
      let id = 0;
      vi.stubGlobal("requestAnimationFrame", (cb: FrameRequestCallback) => {
        queue.set(++id, cb);
        return id;
      });
      vi.stubGlobal("cancelAnimationFrame", (n: number) => queue.delete(n));
      return () => {
        const pending = [...queue.values()];
        queue.clear();
        for (const cb of pending) cb(0);
      };
    }

    function move(el: Element, x: number, y: number, buttons = 0) {
      act(() => {
        el.dispatchEvent(new MouseEvent("pointermove", { clientX: x, clientY: y, buttons, bubbles: true }));
      });
    }

    afterEach(() => {
      vi.unstubAllGlobals();
    });

    it("hover over drawn cell shows tooltip with rank and attention", () => {
      mock.state.itemCount = 1;
      const flush = stubRaf();
      render(<WSIViewer slideId="s1" heatmap={heatmapProp()} heatmapTooltip={tooltipFor} />);
      const el = screen.getByTestId("wsi-canvas");

      move(el, 550, 550);
      expect(screen.queryByTestId("heatmap-tooltip")).toBeNull(); // throttled until the frame
      act(() => flush());
      const tip = screen.getByTestId("heatmap-tooltip");
      expect(tip).toHaveTextContent(TIP);
      expect(tip).not.toHaveAttribute("aria-live");

      // Moving inside the same cell keeps the same DOM node and text.
      move(el, 560, 570);
      act(() => flush());
      expect(screen.getByTestId("heatmap-tooltip")).toBe(tip);

      // An empty cell hides it.
      move(el, 100, 100);
      act(() => flush());
      expect(screen.queryByTestId("heatmap-tooltip")).toBeNull();

      // Pointer leave hides it.
      move(el, 550, 550);
      act(() => flush());
      expect(screen.getByTestId("heatmap-tooltip")).toBeInTheDocument();
      act(() => {
        el.dispatchEvent(new MouseEvent("pointerleave", { bubbles: false }));
      });
      expect(screen.queryByTestId("heatmap-tooltip")).toBeNull();
    });

    it("tooltip is inactive in ROI mode, without a heatmap, with a pressed button and when the heatmap is not drawn", () => {
      mock.state.itemCount = 1;
      const flush = stubRaf();
      const { rerender } = render(
        <WSIViewer slideId="s1" interactionMode="roi" heatmap={heatmapProp()} heatmapTooltip={tooltipFor} />,
      );
      const el = screen.getByTestId("wsi-canvas");
      move(el, 550, 550);
      act(() => flush());
      expect(screen.queryByTestId("heatmap-tooltip")).toBeNull();

      rerender(<WSIViewer slideId="s1" heatmapTooltip={tooltipFor} />);
      move(el, 550, 550);
      act(() => flush());
      expect(screen.queryByTestId("heatmap-tooltip")).toBeNull();

      rerender(<WSIViewer slideId="s1" heatmap={heatmapProp()} heatmapTooltip={tooltipFor} />);
      move(el, 550, 550, 1); // a button is down: a drag-pan is in progress
      act(() => flush());
      expect(screen.queryByTestId("heatmap-tooltip")).toBeNull();

      // A rotated view draws nothing, so nothing is hoverable.
      mock.state.rotation = 90;
      act(() => viewer().fire("update-viewport"));
      move(el, 550, 550);
      act(() => flush());
      expect(screen.queryByTestId("heatmap-tooltip")).toBeNull();
    });

    it("tooltip flips left and up near the container edge", () => {
      mock.state.itemCount = 1;
      const flush = stubRaf();
      render(<WSIViewer slideId="s1" heatmap={heatmapProp()} heatmapTooltip={(p) => `${TIP} @${Math.floor(p.x / 100)}`} />);
      const el = screen.getByTestId("wsi-canvas");
      el.getBoundingClientRect = () =>
        ({ left: 0, top: 0, width: 400, height: 300, right: 400, bottom: 300, x: 0, y: 0 }) as DOMRect;

      move(el, 100, 100);
      act(() => flush());
      let style = screen.getByTestId("heatmap-tooltip").style;
      expect([style.left, style.top, style.right, style.bottom]).toEqual(["108px", "116px", "", ""]);

      move(el, 350, 280);
      act(() => flush());
      style = screen.getByTestId("heatmap-tooltip").style;
      // 400 - 350 = 50 < 160 and 300 - 280 = 20 < 48: anchored by the right and bottom edges instead.
      expect([style.left, style.top, style.right, style.bottom]).toEqual(["", "", "58px", "36px"]);
    });

    it("focusRegion nonce triggers fitBounds(expanded)", () => {
      mock.state.itemCount = 1;
      const region = { x: 400, y: 400, width: 100, height: 50 };
      const { rerender } = render(<WSIViewer slideId="s1" />);
      const fit = viewer().viewport.fitBounds;
      expect(fit).not.toHaveBeenCalled();

      rerender(<WSIViewer slideId="s1" focusRegion={{ ...region, nonce: 1 }} />);
      expect(fit).toHaveBeenCalledTimes(1);
      // 4x about the centre (450, 425): 400 x 200 at (250, 325); immediately is false without reduced motion.
      expect(fit.mock.calls[0][0]).toEqual({ x: 250, y: 325, width: 400, height: 200 });
      expect(fit.mock.calls[0][1]).toBe(false);

      // A new object with the same nonce does not refit.
      rerender(<WSIViewer slideId="s1" focusRegion={{ ...region, nonce: 1 }} />);
      expect(fit).toHaveBeenCalledTimes(1);

      rerender(<WSIViewer slideId="s1" focusRegion={{ ...region, nonce: 2 }} />);
      expect(fit).toHaveBeenCalledTimes(2);
    });

    it("focusRegion near the slide edge is clamped and honours reduced motion", () => {
      mock.state.itemCount = 1;
      const original = window.matchMedia;
      window.matchMedia = ((query: string) => ({ matches: query.includes("reduce"), media: query })) as typeof window.matchMedia;
      try {
        const { rerender } = render(<WSIViewer slideId="s1" />);
        rerender(<WSIViewer slideId="s1" focusRegion={{ x: 950, y: 0, width: 50, height: 50, nonce: 1 }} />);
        const fit = viewer().viewport.fitBounds;
        expect(fit).toHaveBeenCalledTimes(1);
        // 4x of 50 is 200, shifted back inside the 1000 x 1000 slide rather than cropped.
        expect(fit.mock.calls[0][0]).toEqual({ x: 800, y: 0, width: 200, height: 200 });
        expect(fit.mock.calls[0][1]).toBe(true);
      } finally {
        window.matchMedia = original;
      }
    });

    it("outlines draw dual rings and a rank label", () => {
      mock.state.itemCount = 1;
      const highlights = [
        { rank: 1, x: 100, y: 100, w: 40, h: 40, focused: true },
        { rank: 2, x: 300, y: 100, w: 30, h: 30 },
        { rank: 3, x: 500, y: 100, w: 20, h: 20 }, // narrower than 24 px on screen: no label
      ];
      render(<WSIViewer slideId="s1" highlights={highlights} />);
      sizeOverlay(800, 600);
      const ctx = overlayContext();
      const strokes: Array<{ rect: number[]; width: number; style: string; dash: number[] }> = [];
      const real = ctx.strokeRect.bind(ctx);
      let dash: number[] = [];
      const realDash = ctx.setLineDash.bind(ctx);
      ctx.setLineDash = ((d: number[]) => {
        dash = d;
        realDash(d);
      }) as typeof ctx.setLineDash;
      ctx.strokeRect = ((x: number, y: number, w: number, h: number) => {
        strokes.push({ rect: [x, y, w, h], width: ctx.lineWidth, style: String(ctx.strokeStyle), dash: [...dash] });
        real(x, y, w, h);
      }) as typeof ctx.strokeRect;

      ctx.__calls.length = 0;
      act(() => viewer().fire("update-viewport"));

      const forRect = (x: number) => strokes.filter((s) => s.rect[0] === x);
      // Unfocused: a 4 px black ring, then a 1.5 px white ring.
      expect(forRect(300).map(({ width, style }) => [width, style])).toEqual([
        [4, "rgba(0,0,0,0.85)"],
        [1.5, "#ffffff"],
      ]);
      // Focused: black 6 px, accent 3 px on the rect, then a dashed white 1.5 px ring 4 px outside.
      expect(forRect(100).map(({ width, style }) => [width, style])).toEqual([
        [6, "rgba(0,0,0,0.85)"],
        [3, "#4aa3df"],
      ]);
      const ring = strokes.find((s) => s.rect[0] === 96);
      expect(ring).toMatchObject({ rect: [96, 96, 48, 48], width: 1.5, style: "#ffffff", dash: [4, 3] });
      expect(calls(ctx, "setLineDash").map(([, a]) => a[0])).toContainEqual([4, 3]);
      // The dash is reset so later strokes (ROI) are solid.
      const dashCalls = calls(ctx, "setLineDash");
      expect(dashCalls[dashCalls.length - 1][1][0]).toEqual([]);

      // Rank labels only on rects at least 24 px wide.
      const labels = calls(ctx, "fillText").map(([, a]) => a[0]);
      expect(labels).toEqual(["1", "2"]);
    });

    it("off-screen outlines get no label and no rings (CR-FE-02)", () => {
      mock.state.itemCount = 1;
      const highlights = [
        { rank: 1, x: 100, y: 100, w: 40, h: 40 },
        { rank: 2, x: 2000, y: 100, w: 40, h: 40 },
      ];
      render(<WSIViewer slideId="s1" highlights={highlights} />);
      sizeOverlay(800, 600);
      const ctx = overlayContext();
      ctx.__calls.length = 0;
      act(() => viewer().fire("update-viewport"));

      expect(calls(ctx, "fillText").map(([, a]) => a[0])).toEqual(["1"]);
      expect(calls(ctx, "strokeRect").some(([, a]) => (a as number[])[0] === 2000)).toBe(false);
      expect(calls(ctx, "strokeRect").some(([, a]) => (a as number[])[0] === 100)).toBe(true);
    });

    describe("outline visibility boundary (XAI-03, CR-FE-02)", () => {
      type Box = { rank: number; x: number; y: number; w: number; h: number };
      type Rect = [number, number, number, number];
      const intersects = (a: Rect, b: Rect) =>
        a[0] <= b[0] + b[2] && b[0] <= a[0] + a[2] && a[1] <= b[1] + b[3] && b[1] <= a[1] + a[3];
      const CANVAS: Rect = [0, 0, 800, 600];

      /** Draws the outlines on an 800 x 600 canvas and returns the label pills, the strokes and the label texts. */
      function drawOutlines(highlights: Box[]) {
        mock.state.itemCount = 1;
        render(<WSIViewer slideId="s1" highlights={highlights} />);
        sizeOverlay(800, 600);
        const ctx = overlayContext();
        const pills: Rect[] = [];
        const strokes: Rect[] = [];
        const realFill = ctx.fillRect.bind(ctx);
        const realStroke = ctx.strokeRect.bind(ctx);
        ctx.fillRect = ((x: number, y: number, w: number, h: number) => {
          if (ctx.fillStyle === "rgba(0,0,0,0.75)") pills.push([x, y, w, h]);
          realFill(x, y, w, h);
        }) as typeof ctx.fillRect;
        ctx.strokeRect = ((x: number, y: number, w: number, h: number) => {
          strokes.push([x, y, w, h]);
          realStroke(x, y, w, h);
        }) as typeof ctx.strokeRect;
        ctx.__calls.length = 0;
        act(() => viewer().fire("update-viewport"));
        const labels = calls(ctx, "fillText").map(([, a]) => a[0] as string);
        return { pills, strokes, labels };
      }

      it("a box that only touches a canvas edge is not visible: no label, no stroke", () => {
        const touching: Box[] = [
          { rank: 1, x: -40, y: 100, w: 40, h: 40 }, // right edge at 0
          { rank: 2, x: 100, y: -40, w: 40, h: 40 }, // bottom edge at 0
          { rank: 3, x: 800, y: 100, w: 40, h: 40 }, // left edge at cssW
          { rank: 4, x: 100, y: 600, w: 40, h: 40 }, // top edge at cssH
        ];
        const { labels, strokes } = drawOutlines(touching);
        expect(labels).toEqual([]);
        expect(strokes).toEqual([]);
      });

      it("a box overlapping the canvas by 1 px is visible and its label is clamped inside the canvas", () => {
        const PILL_W = 14; // measureText mock: 6 px per character + 8 px padding
        const PILL_H = 19; // 11 px font + 8 px padding
        const overlapping: Box[] = [
          { rank: 1, x: -39, y: 100, w: 40, h: 40 },
          { rank: 2, x: 100, y: -39, w: 40, h: 40 },
          { rank: 3, x: 799, y: 300, w: 40, h: 40 },
          { rank: 4, x: 300, y: 599, w: 40, h: 40 },
        ];
        const { labels, pills, strokes } = drawOutlines(overlapping);
        expect(labels).toEqual(["1", "2", "3", "4"]);
        expect(pills).toEqual([
          [0, 100, PILL_W, PILL_H],
          [100, 0, PILL_W, PILL_H],
          [800 - PILL_W, 300, PILL_W, PILL_H],
          [300, 600 - PILL_H, PILL_W, PILL_H],
        ]);
        // Each visible box is stroked (underlay pass and ring pass).
        expect(strokes).toHaveLength(8);
      });

      it("at DPR 2 the visibility test runs on the snapped box", () => {
        const original = window.devicePixelRatio;
        Object.defineProperty(window, "devicePixelRatio", { value: 2, configurable: true });
        try {
          const boxes: Box[] = [
            { rank: 1, x: -40, y: 100, w: 40, h: 40 }, // snapped right edge exactly 0: not visible
            { rank: 2, x: -39.8, y: 200, w: 40, h: 40 }, // raw right edge 0.2 snaps to 0: not visible
            { rank: 3, x: -39.5, y: 300, w: 40, h: 40 }, // snapped right edge 0.5: visible
            { rank: 4, x: -39.7, y: 400, w: 40, h: 40 }, // raw right edge 0.3 snaps to 0.5: visible
          ];
          const { labels, pills } = drawOutlines(boxes);
          expect(labels).toEqual(["3", "4"]);
          expect(pills.map((r) => r[1])).toEqual([300, 400]);
          expect(pills.every((r) => r[0] === 0)).toBe(true);
        } finally {
          Object.defineProperty(window, "devicePixelRatio", { value: original, configurable: true });
        }
      });

      it("every label pill sits on a stroked outline that intersects the canvas (no ghost chips)", () => {
        const row: Box[] = [];
        for (let x = -100, rank = 1; x <= 900; x += 50, rank++) row.push({ rank, x, y: 100, w: 40, h: 40 });
        const { labels, pills, strokes } = drawOutlines(row);
        const onCanvas = strokes.filter((r) => intersects(r, CANVAS));
        expect(pills.length).toBe(labels.length);
        for (const pill of pills) {
          expect(onCanvas.some((r) => intersects(pill, r))).toBe(true);
        }
        // Boxes at x 0..750 intersect the canvas; those at -100, -50 and 800..900 do not. Two passes per box.
        expect(labels.length).toBeLessThanOrEqual(onCanvas.length / 2);
        expect(labels).toHaveLength(16);
        expect(strokes).toHaveLength(32);
      });
    });

    it("outlines draw at most k + 4 rects and snap to device pixels", () => {
      mock.state.itemCount = 1;
      const original = window.devicePixelRatio;
      Object.defineProperty(window, "devicePixelRatio", { value: 2, configurable: true });
      try {
        const many = Array.from({ length: 60 }, (_, i) => ({ rank: i + 1, x: 10 + i * 3, y: 10, w: 30, h: 30 }));
        render(<WSIViewer slideId="s1" highlights={many} />);
        sizeOverlay(800, 600);
        const ctx = overlayContext();
        ctx.__calls.length = 0;
        act(() => viewer().fire("update-viewport"));
        // Two passes over at most 36 rects.
        expect(calls(ctx, "strokeRect")).toHaveLength(72);
        const first = calls(ctx, "strokeRect")[0][1] as number[];
        expect(first.every((v) => Math.round(v * 2) / 2 === v)).toBe(true);
      } finally {
        Object.defineProperty(window, "devicePixelRatio", { value: original, configurable: true });
      }
    });
  });
});

describe("WSIViewer zoom value", () => {
  it("reports the zoom an animated move ends on, not only the one it starts from", async () => {
    const onZoom = vi.fn();
    render(<WSIViewer slideId="slide_1" onZoom={onZoom} />);
    act(() => viewer().fire("zoom"));
    await waitFor(() => expect(onZoom).toHaveBeenLastCalledWith(1));
    viewer().viewport.getZoom = () => 70;
    act(() => viewer().fire("animation-finish"));
    await waitFor(() => expect(onZoom).toHaveBeenLastCalledWith(70));
  });
});
