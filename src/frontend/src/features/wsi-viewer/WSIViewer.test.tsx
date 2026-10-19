import { describe, expect, it, vi, beforeEach } from "vitest";
import { act, render, screen } from "@testing-library/react";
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
      getRotation: () => 0,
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

describe("WSIViewer", () => {
  beforeEach(() => {
    destroyMock.mockClear();
    mock.state.itemCount = 0;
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
});
