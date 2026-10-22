import "@testing-library/jest-dom/vitest";

/**
 * jsdom shims for the viewer and Screening component tests (research F9).
 *
 * jsdom has no ResizeObserver, no Image.decode and no matchMedia, and its canvas getContext returns null.
 * Each shim is installed only when the real API is absent, except the canvas context, which always replaces
 * jsdom's null-returning stub with a recording fake so drawing code can be asserted.
 */

/** A recorded canvas call: the method name and the arguments it received. */
export type RecordedCall = [name: string, args: unknown[]];

/** The fake 2D context handed out by `HTMLCanvasElement.prototype.getContext("2d")`. */
export interface RecordingContext2D {
  canvas: HTMLCanvasElement;
  /** Every method call in order, as `[name, args]`. */
  __calls: RecordedCall[];
  globalAlpha: number;
  imageSmoothingEnabled: boolean;
  lineWidth: number;
  strokeStyle: string;
  fillStyle: string;
  font: string;
  [method: string]: unknown;
}

/** What a test sees when it asks a canvas for its 2D context: the real API surface plus the call log. */
export type RecordingCanvasContext = CanvasRenderingContext2D & { __calls: RecordedCall[] };

/** A ResizeObserver instance as recorded for tests: fire it with `trigger()`. */
export interface RecordedResizeObserver {
  callback: ResizeObserverCallback;
  observed: Element[];
  disconnected: boolean;
  /** Invoke the callback with one entry per observed element (or the supplied entries). */
  trigger: (entries?: ResizeObserverEntry[]) => void;
}

declare global {
  // eslint-disable-next-line no-var
  var __resizeObservers: RecordedResizeObserver[];
}

// --- ResizeObserver ---------------------------------------------------------
globalThis.__resizeObservers = [];

if (typeof globalThis.ResizeObserver === "undefined") {
  class ResizeObserverShim implements ResizeObserver, RecordedResizeObserver {
    callback: ResizeObserverCallback;
    observed: Element[] = [];
    disconnected = false;

    constructor(callback: ResizeObserverCallback) {
      this.callback = callback;
      globalThis.__resizeObservers.push(this);
    }

    observe(target: Element): void {
      if (!this.observed.includes(target)) {
        this.observed.push(target);
      }
    }

    unobserve(target: Element): void {
      this.observed = this.observed.filter((el) => el !== target);
    }

    disconnect(): void {
      this.observed = [];
      this.disconnected = true;
    }

    trigger(entries?: ResizeObserverEntry[]): void {
      const list =
        entries ??
        this.observed.map((target) => {
          const rect = target.getBoundingClientRect();
          return {
            target,
            contentRect: rect,
            borderBoxSize: [],
            contentBoxSize: [],
            devicePixelContentBoxSize: [],
          } as unknown as ResizeObserverEntry;
        });
      this.callback(list, this);
    }
  }
  globalThis.ResizeObserver = ResizeObserverShim as unknown as typeof ResizeObserver;
}

// --- recording 2D canvas context --------------------------------------------
const RECORDED_METHODS = [
  "drawImage",
  "clearRect",
  "fillRect",
  "strokeRect",
  "beginPath",
  "rect",
  "stroke",
  "fill",
  "fillText",
  "setTransform",
  "save",
  "restore",
  "setLineDash",
  "moveTo",
  "lineTo",
] as const;

const contexts = new WeakMap<HTMLCanvasElement, RecordingContext2D>();

function createRecordingContext(canvas: HTMLCanvasElement): RecordingContext2D {
  const calls: RecordedCall[] = [];
  const ctx: RecordingContext2D = {
    canvas,
    __calls: calls,
    globalAlpha: 1,
    imageSmoothingEnabled: true,
    lineWidth: 1,
    strokeStyle: "#000000",
    fillStyle: "#000000",
    font: "10px sans-serif",
  };
  for (const name of RECORDED_METHODS) {
    ctx[name] = (...args: unknown[]) => {
      calls.push([name, args]);
    };
  }
  ctx.measureText = (...args: unknown[]) => {
    calls.push(["measureText", args]);
    return { width: String(args[0] ?? "").length * 6 };
  };
  return ctx;
}

HTMLCanvasElement.prototype.getContext = function getContext(this: HTMLCanvasElement, contextId: string) {
  if (contextId !== "2d") {
    return null;
  }
  let ctx = contexts.get(this);
  if (!ctx) {
    ctx = createRecordingContext(this);
    contexts.set(this, ctx);
  }
  return ctx as unknown as CanvasRenderingContext2D;
} as typeof HTMLCanvasElement.prototype.getContext;

// --- HTMLImageElement.decode --------------------------------------------------
if (typeof HTMLImageElement.prototype.decode !== "function") {
  HTMLImageElement.prototype.decode = function decode(): Promise<void> {
    return Promise.resolve();
  };
}

// --- window.matchMedia --------------------------------------------------------
if (typeof window.matchMedia !== "function") {
  window.matchMedia = (query: string): MediaQueryList =>
    ({
      matches: false,
      media: query,
      onchange: null,
      addEventListener: () => undefined,
      removeEventListener: () => undefined,
      addListener: () => undefined,
      removeListener: () => undefined,
      dispatchEvent: () => false,
    }) as MediaQueryList;
}
