import { describe, expect, it, vi, beforeEach } from "vitest";
import { act, render, screen } from "@testing-library/react";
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
});
