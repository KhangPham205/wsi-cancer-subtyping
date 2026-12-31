import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import OpenSeadragon from "openseadragon";
import { formatNumber, useLang, useT } from "../../i18n";
import { buildDziUrl } from "../../services/api";
import type { PatchRecordSummary, ROISpec } from "../../services/api";
import { cullRects, expandRect, visibleCellRect } from "./heatmapLayer";
import type { HeatmapGrid, Level0Rect } from "./heatmapLayer";

/** Upper bound on patch-grid rects stroked per frame (D-29); beyond it the HUD asks the user to zoom in. */
const MAX_RENDER = 4000;

/** Outline budget per frame: k <= 32 top patches (D-11) plus 4 spare, stroked in two passes (UI-SPEC canvas contract). */
const MAX_OUTLINES = 36;

/** Focus zoom: the focused patch is shown with this much surrounding context (D-31). */
const FOCUS_EXPANSION = 4;

/** Tooltip placement (D-30): 8 px right and 16 px below the pointer, flipped within 160 x 48 px of the edge. */
const TIP_OFFSET_X = 8;
const TIP_OFFSET_Y = 16;
const TIP_FLIP_X = 160;
const TIP_FLIP_Y = 48;

/** Canvas colours; the canvas cannot read CSS custom properties, so --accent is repeated here as the ROI does. */
const OUTLINE_UNDERLAY = "rgba(0,0,0,0.85)";
const OUTLINE_RING = "#ffffff";
const ACCENT = "#4aa3df";

/** Viridis stops for the HUD layer chip when the caller supplies no legend stops (UI-SPEC HUD). */
const VIRIDIS_STOPS = ["#440154", "#414487", "#2a788e", "#22a884", "#7ad151", "#fde725"];

/**
 * The heatmap layer of the viewer (D-24). The image is the server-rendered 1 px/cell PNG, already decoded by the
 * caller; `caption` is required whenever a heatmap is passed so the compiler enforces R-19 at the call site.
 * `legend` (gradient stops for the HUD chip) and `syntheticLabel` (the badge text of a synthetic heatmap) are two
 * additive optional fields beyond the D-24 shape: the UI-SPEC HUD needs both and the viewer owns no strings.
 */
export interface ViewerHeatmap {
  image: CanvasImageSource;
  grid: HeatmapGrid;
  opacity: number;
  caption: string;
  synthetic?: boolean;
  legend?: string[];
  syntheticLabel?: string;
}

/** A top-k patch outline in level-0 pixels (D-31); `focused` marks the one the user asked to see. */
export interface ViewerHighlight {
  rank: number;
  x: number;
  y: number;
  w: number;
  h: number;
  focused?: boolean;
}

/** A level-0 region to fit the viewport to; a new `nonce` requests a new fit even for the same rectangle (D-31). */
export interface ViewerFocusRegion {
  x: number;
  y: number;
  width: number;
  height: number;
  nonce: number;
}

/** The hover tooltip as laid out for the last hovered cell; `w`/`h` are the container size used to flip it. */
interface TooltipState {
  text: string;
  x: number;
  y: number;
  w: number;
  h: number;
}

/** Why the heatmap is not drawn although one was passed; each maps to a HUD note (D-28). */
type HeatmapNote = "rotated" | "size_mismatch" | "image_error";

const HEATMAP_NOTE_KEY = {
  rotated: "viewer.heatmap_rotated",
  size_mismatch: "viewer.heatmap_size_mismatch",
  image_error: "heatmap.image_error",
} as const;

/** Natural pixel size of a canvas image source, or null when the source type exposes no numeric size. */
function imageSize(image: CanvasImageSource): { w: number; h: number } | null {
  const src = image as { naturalWidth?: unknown; naturalHeight?: unknown; width?: unknown; height?: unknown };
  if (typeof src.naturalWidth === "number" && typeof src.naturalHeight === "number") {
    return { w: src.naturalWidth, h: src.naturalHeight };
  }
  if (typeof src.width === "number" && typeof src.height === "number") {
    return { w: src.width, h: src.height };
  }
  return null;
}

/**
 * Per-frame timing recorder installed by the Playwright perf spec (D-53). It exists only in test pages; the viewer
 * records into it when present and runs no timing code otherwise.
 * - `frames`: ms from the start of `viewport.update` to the end of our `update-viewport` handler, for frames that
 *   raised `viewport-change`.
 * - `tileOnlyFrames`: the same span for redraws without a viewport change (tile loads).
 * - `overlay`: ms spent in our own overlay draw, a diagnostic that is never the gate.
 * - `t0_source`: where t0 was taken, `"viewport.update"` or the `"viewport-change"` fallback.
 */
export interface WsiPerfRecorder {
  frames: number[];
  tileOnlyFrames: number[];
  overlay: number[];
  t0_source: string;
}

declare global {
  interface Window {
    __WSI_PERF__?: WsiPerfRecorder;
  }
}

interface WSIViewerProps {
  slideId: string | null;
  onError?: (message: string) => void;
  onZoom?: (zoom: number) => void;
  // Phase 2: tissue mask overlay
  tissueOverlayUrl?: string | null;
  overlayOpacity?: number;
  // Phase 2: ROI selection
  interactionMode?: "navigate" | "roi";
  onROISelect?: (roi: ROISpec) => void;
  roi?: ROISpec | null;
  // Phase 2: patch grid
  patchGrid?: PatchRecordSummary[] | null;
  showPatchGrid?: boolean;
  // Phase 10: attention heatmap layer (D-24)
  heatmap?: ViewerHeatmap | null;
  highlights?: ViewerHighlight[];
  focusRegion?: ViewerFocusRegion | null;
  /** Text for a level-0 point, or null when nothing is hoverable there (outside the drawn cells). */
  heatmapTooltip?: (level0: { x: number; y: number }) => string | null;
}

type ViewerStatus = "idle" | "loading" | "ready" | "error";

/**
 * Reusable OpenSeadragon-based WSI viewer with Phase 2 extensions.
 *
 * Coordinate convention: level-0 image pixels, origin top-left, x right, y down.
 * The viewer instance lives in a ref and is created once; slide changes open a
 * new DZI source without recreating the viewer. StrictMode-safe.
 *
 * Phase 2 additions:
 * - Tissue mask overlay via OSD overlay API (aligned to full image extent).
 * - ROI selection mode (drag to select rectangle → level-0 coords).
 * - Patch grid visualization (canvas overlay, viewport-aware rendering).
 */
export function WSIViewer({
  slideId,
  onError,
  onZoom,
  tissueOverlayUrl,
  overlayOpacity = 0.4,
  interactionMode = "navigate",
  onROISelect,
  roi,
  patchGrid,
  showPatchGrid = false,
  heatmap,
  highlights,
  focusRegion,
  heatmapTooltip,
}: WSIViewerProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const overlayCanvasRef = useRef<HTMLCanvasElement>(null);
  const viewerRef = useRef<OpenSeadragon.Viewer | null>(null);
  // The draw function is reassigned on every render so OSD handlers registered once never run a stale closure (D-25).
  const drawRef = useRef<() => void>(() => undefined);
  // Overlay canvas size in CSS pixels; the backing store is cssSize * devicePixelRatio (D-27).
  const cssSizeRef = useRef({ w: 0, h: 0 });
  // DOM overlays by key; the heatmap, grid, outlines and ROI are canvas layers (D-26).
  const overlaysRef = useRef(new Map<"tissue", HTMLElement>());
  // Perf-hook bookkeeping (D-53): frame start, whether this frame raised viewport-change, wrapped viewports.
  const perfRef = useRef({ t0: 0, marked: false, fallback: false, wrapped: new WeakSet<object>() });
  const t = useT();
  const [lang] = useLang();
  // The open-failed fallback text is chosen when OSD reports the failure; a ref keeps the open effect from re-running.
  const tRef = useRef(t);
  tRef.current = t;
  const onErrorRef = useRef(onError);
  const onZoomRef = useRef(onZoom);
  const onROISelectRef = useRef(onROISelect);
  onErrorRef.current = onError;
  onZoomRef.current = onZoom;
  onROISelectRef.current = onROISelect;

  const [status, setStatus] = useState<ViewerStatus>("idle");
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [coords, setCoords] = useState<{ x: number; y: number } | null>(null);
  const [zoom, setZoom] = useState<number | null>(null);
  const [denseHint, setDenseHint] = useState(false);
  // Set by the draw function when a passed heatmap is skipped (rotated view, size mismatch, undrawable image).
  const [heatmapNote, setHeatmapNote] = useState<HeatmapNote | null>(null);
  // Last note a console.warn was issued for, so a size mismatch warns once and not on every frame.
  const warnedNoteRef = useRef<HeatmapNote | null>(null);
  // True when the last frame actually drew the heatmap; the hover tooltip is only offered over a drawn heatmap.
  const heatmapDrawnRef = useRef(false);
  const heatmapTooltipRef = useRef(heatmapTooltip);
  heatmapTooltipRef.current = heatmapTooltip;
  const [tooltip, setTooltip] = useState<TooltipState | null>(null);
  // Container font family for rank labels, read once on first use rather than per frame.
  const fontFamilyRef = useRef<string | null>(null);
  // Nonce of the last focusRegion acted on, so a re-render with the same nonce never refits.
  const handledFocusNonceRef = useRef<number | null>(null);

  // Patch grid as level-0 rects, rebuilt only when the grid changes so a frame does no per-patch allocation.
  const level0Rects = useMemo<Level0Rect[]>(
    () =>
      (patchGrid ?? []).map((p) => ({ x: p.x_level0, y: p.y_level0, width: p.width_level0, height: p.height_level0 })),
    [patchGrid],
  );

  // ROI drag state (in viewer pixel coordinates).
  const roiDragRef = useRef<{
    start: OpenSeadragon.Point | null;
    rect: HTMLDivElement | null;
  }>({ start: null, rect: null });

  // --- overlay canvas sizing (D-27) -----------------------------------------
  // Sets the backing store to round(css * dpr) and a dpr transform so the draw code works in CSS pixels. It runs on
  // container resize only; each frame just clears the canvas.
  const sizeCanvas = useCallback((cssW?: number, cssH?: number) => {
    const canvas = overlayCanvasRef.current;
    const el = containerRef.current;
    if (!canvas || !el) return;
    if (cssW === undefined || cssH === undefined) {
      const rect = el.getBoundingClientRect();
      cssW = rect.width;
      cssH = rect.height;
    }
    const dpr = window.devicePixelRatio || 1;
    canvas.width = Math.round(cssW * dpr);
    canvas.height = Math.round(cssH * dpr);
    cssSizeRef.current = { w: cssW, h: cssH };
    canvas.getContext("2d")?.setTransform(dpr, 0, 0, dpr, 0, 0);
  }, []);

  // Perf-only: wrap viewport.update once so t0 is stamped before spring update and tile selection (D-53). OSD's
  // updateOnce calls viewer.viewport.update() as a property lookup, so an instance-level wrapper is seen. If the
  // wrapper cannot be installed, t0 falls back to our viewport-change handler, which misses world.update.
  const installPerfWrapper = useCallback((viewer: OpenSeadragon.Viewer) => {
    const perf = window.__WSI_PERF__;
    if (!perf) return;
    const state = perfRef.current;
    const viewport = viewer.viewport as unknown as { update: (...args: unknown[]) => boolean };
    if (state.wrapped.has(viewport)) return;
    try {
      const original = viewport.update;
      viewport.update = function wrappedUpdate(this: unknown, ...args: unknown[]) {
        state.t0 = performance.now();
        return original.apply(this, args);
      };
      state.wrapped.add(viewport);
      state.fallback = false;
      perf.t0_source = "viewport.update";
    } catch {
      state.fallback = true;
      perf.t0_source = "viewport-change";
    }
  }, []);

  // --- init viewer once -----------------------------------------------------
  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;

    const viewer = OpenSeadragon({
      element: el,
      prefixUrl: `${import.meta.env.BASE_URL}osd-images/`,
      showNavigationControl: true,
      showNavigator: true,
      navigatorPosition: "BOTTOM_RIGHT",
      navigatorSizeRatio: 0.18,
      showZoomControl: true,
      showHomeControl: true,
      showFullPageControl: true,
      minZoomImageRatio: 0.5,
      maxZoomPixelRatio: 2,
      smoothTileEdgesMinZoom: 1.1,
      gestureSettingsMouse: { scrollToZoom: true, clickToZoom: false, dblClickToZoom: true, dragToPan: true },
    });
    viewerRef.current = viewer;

    // zoom/pan only refresh the HUD, throttled with rAF; the overlay is redrawn by update-viewport below.
    let raf = 0;
    const onViewportChange = () => {
      if (raf) return;
      raf = requestAnimationFrame(() => {
        raf = 0;
        const z = viewer.viewport.getZoom(true);
        setZoom(z);
        onZoomRef.current?.(z);
      });
    };
    // OSD raises update-viewport after every world draw, so the overlay follows the animated viewport (D-25).
    // With window.__WSI_PERF__ present, also time the frame (D-53); nothing is timed otherwise.
    const onUpdateViewport = () => {
      const perf = window.__WSI_PERF__;
      if (!perf) {
        drawRef.current();
        return;
      }
      const state = perfRef.current;
      const overlayStart = performance.now();
      drawRef.current();
      const t1 = performance.now();
      perf.overlay.push(t1 - overlayStart);
      // Without a usable t0 (fallback stamps only on viewport-change) tile-only frames cannot be timed honestly.
      if (state.t0 > 0 && (state.marked || !state.fallback)) {
        (state.marked ? perf.frames : perf.tileOnlyFrames).push(t1 - state.t0);
      }
      state.marked = false;
      state.t0 = 0;
    };
    const onViewportChangeFrame = () => {
      if (!window.__WSI_PERF__) return;
      const state = perfRef.current;
      state.marked = true;
      if (state.fallback) state.t0 = performance.now();
    };
    const onResize = () => {
      sizeCanvas();
      drawRef.current();
    };
    viewer.addHandler("zoom", onViewportChange);
    viewer.addHandler("pan", onViewportChange);
    // zoom fires once, when an animated move starts; read the value it ends on as well.
    viewer.addHandler("animation-finish", onViewportChange);
    viewer.addHandler("viewport-change", onViewportChangeFrame);
    viewer.addHandler("update-viewport", onUpdateViewport);
    viewer.addHandler("resize", onResize);

    return () => {
      if (raf) cancelAnimationFrame(raf);
      viewer.removeHandler("zoom", onViewportChange);
      viewer.removeHandler("pan", onViewportChange);
      viewer.removeHandler("animation-finish", onViewportChange);
      viewer.removeHandler("viewport-change", onViewportChangeFrame);
      viewer.removeHandler("update-viewport", onUpdateViewport);
      viewer.removeHandler("resize", onResize);
      viewer.destroy();
      viewerRef.current = null;
    };
  }, [sizeCanvas]);

  // --- keep the overlay canvas sized to the container -----------------------
  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;
    sizeCanvas();
    drawRef.current();
    if (typeof ResizeObserver !== "undefined") {
      const observer = new ResizeObserver((entries) => {
        const rect = entries[entries.length - 1]?.contentRect ?? el.getBoundingClientRect();
        sizeCanvas(rect.width, rect.height);
        drawRef.current();
      });
      observer.observe(el);
      return () => observer.disconnect();
    }
    // Fallback where ResizeObserver is missing: window resize.
    const onWindowResize = () => {
      sizeCanvas();
      drawRef.current();
    };
    window.addEventListener("resize", onWindowResize);
    return () => window.removeEventListener("resize", onWindowResize);
  }, [sizeCanvas]);

  // --- open/close on slide change ------------------------------------------
  useEffect(() => {
    const viewer = viewerRef.current;
    if (!viewer) return;

    if (!slideId) {
      viewer.close();
      setStatus("idle");
      setErrorMsg(null);
      setCoords(null);
      setZoom(null);
      return;
    }

    setStatus("loading");
    setErrorMsg(null);
    setCoords(null);

    const onOpen = () => {
      installPerfWrapper(viewer);
      setStatus("ready");
    };
    const onOpenFailed = (event: OpenSeadragon.ViewerEvent) => {
      const msg = (event as { message?: string }).message ?? tRef.current("viewer.open_failed");
      setStatus("error");
      setErrorMsg(msg);
      onErrorRef.current?.(msg);
    };

    viewer.addOnceHandler("open", onOpen);
    viewer.addOnceHandler("open-failed", onOpenFailed);
    viewer.open(buildDziUrl(slideId));

    return () => {
      viewer.removeHandler("open", onOpen);
      viewer.removeHandler("open-failed", onOpenFailed);
    };
  }, [slideId, installPerfWrapper]);

  // --- tissue mask overlay --------------------------------------------------
  useEffect(() => {
    const viewer = viewerRef.current;
    if (!viewer || !slideId) return;
    if (viewer.world.getItemCount() === 0) return;

    // Keyed overlays (D-26): remove only our own previous element, never other overlays.
    const previous = overlaysRef.current.get("tissue");
    if (previous) {
      viewer.removeOverlay(previous);
      overlaysRef.current.delete("tissue");
    }

    if (!tissueOverlayUrl) return;

    const tiled = viewer.world.getItemAt(0);
    const imgRect = new OpenSeadragon.Rect(0, 0, tiled.getContentSize().x, tiled.getContentSize().y);
    const viewportRect = tiled.imageToViewportRectangle(imgRect);

    const img = document.createElement("img");
    img.src = tissueOverlayUrl;
    img.style.opacity = String(overlayOpacity);
    img.style.pointerEvents = "none";
    img.crossOrigin = "anonymous";

    viewer.addOverlay({
      element: img,
      location: viewportRect,
      placement: OpenSeadragon.Placement.TOP_LEFT,
    });

    overlaysRef.current.set("tissue", img);

    return () => {
      if (overlaysRef.current.get("tissue") === img) {
        overlaysRef.current.delete("tissue");
        // After unmount the viewer is destroyed and takes its overlays with it.
        if (viewerRef.current === viewer) viewer.removeOverlay(img);
      }
    };
  }, [tissueOverlayUrl, overlayOpacity, slideId, status]);

  // --- ROI selection handlers -----------------------------------------------
  const handleCanvasMouseDown = useCallback(
    (e: React.MouseEvent<HTMLDivElement>) => {
      if (interactionMode !== "roi") return;
      const viewer = viewerRef.current;
      const el = containerRef.current;
      if (!viewer || !el) return;
      if (viewer.world.getItemCount() === 0) return;

      const rect = el.getBoundingClientRect();
      const pixel = new OpenSeadragon.Point(e.clientX - rect.left, e.clientY - rect.top);
      roiDragRef.current.start = pixel;

      // Create selection rectangle element.
      const selRect = document.createElement("div");
      selRect.style.position = "absolute";
      selRect.style.border = "2px dashed #4aa3df";
      selRect.style.background = "rgba(74, 163, 223, 0.15)";
      selRect.style.pointerEvents = "none";
      selRect.style.left = `${pixel.x}px`;
      selRect.style.top = `${pixel.y}px`;
      selRect.style.width = "0px";
      selRect.style.height = "0px";
      el.appendChild(selRect);
      roiDragRef.current.rect = selRect;
    },
    [interactionMode],
  );

  const handleCanvasMouseMove = useCallback(
    (e: React.MouseEvent<HTMLDivElement>) => {
      if (interactionMode !== "roi") return;
      const el = containerRef.current;
      const start = roiDragRef.current.start;
      const selRect = roiDragRef.current.rect;
      if (!el || !start || !selRect) return;

      const rect = el.getBoundingClientRect();
      const cx = e.clientX - rect.left;
      const cy = e.clientY - rect.top;

      const left = Math.min(start.x, cx);
      const top = Math.min(start.y, cy);
      const w = Math.abs(cx - start.x);
      const h = Math.abs(cy - start.y);

      selRect.style.left = `${left}px`;
      selRect.style.top = `${top}px`;
      selRect.style.width = `${w}px`;
      selRect.style.height = `${h}px`;
    },
    [interactionMode],
  );

  const handleCanvasMouseUp = useCallback(
    (e: React.MouseEvent<HTMLDivElement>) => {
      if (interactionMode !== "roi") return;
      const viewer = viewerRef.current;
      const el = containerRef.current;
      const start = roiDragRef.current.start;
      const selRect = roiDragRef.current.rect;
      if (!viewer || !el || !start || !selRect) return;

      const rect = el.getBoundingClientRect();
      const cx = e.clientX - rect.left;
      const cy = e.clientY - rect.top;

      // Clean up selection rectangle.
      el.removeChild(selRect);
      roiDragRef.current.start = null;
      roiDragRef.current.rect = null;

      if (viewer.world.getItemCount() === 0) return;
      const tiled = viewer.world.getItemAt(0);

      // Convert both corners to level-0 image coordinates.
      const p1 = viewer.viewport.pointFromPixel(start);
      const p2 = viewer.viewport.pointFromPixel(new OpenSeadragon.Point(cx, cy));
      const img1 = tiled.viewportToImageCoordinates(p1);
      const img2 = tiled.viewportToImageCoordinates(p2);

      const x = Math.round(Math.min(img1.x, img2.x));
      const y = Math.round(Math.min(img1.y, img2.y));
      const w = Math.round(Math.abs(img2.x - img1.x));
      const h = Math.round(Math.abs(img2.y - img1.y));

      // Ignore negligible selections.
      if (w < 5 || h < 5) return;

      onROISelectRef.current?.({ x, y, width: w, height: h });
    },
    [interactionMode],
  );

  // --- click → level-0 image pixel coordinates ------------------------------
  const handleCanvasClick = useCallback(
    (e: React.MouseEvent<HTMLDivElement>) => {
      if (interactionMode === "roi") return; // Don't show coords in ROI mode.
      const viewer = viewerRef.current;
      const el = containerRef.current;
      if (!viewer || !el) return;
      if (viewer.world.getItemCount() === 0) return;
      const tiled = viewer.world.getItemAt(0);

      const rect = el.getBoundingClientRect();
      const pixel = new OpenSeadragon.Point(e.clientX - rect.left, e.clientY - rect.top);
      const viewportPoint = viewer.viewport.pointFromPixel(pixel);
      const img = tiled.viewportToImageCoordinates(viewportPoint);
      const size = tiled.getContentSize();
      if (img.x >= 0 && img.x < size.x && img.y >= 0 && img.y < size.y) {
        setCoords({ x: Math.round(img.x), y: Math.round(img.y) });
      } else {
        setCoords(null);
      }
    },
    [interactionMode],
  );

  // --- patch grid + ROI overlay drawing (canvas) -----------------------------
  // A plain function, not a callback: it reads the props of the render it was created in and is published through
  // drawRef so the OSD handlers always call the newest one (D-25). All conversions use current = true so overlays
  // follow the animated viewport instead of its target.
  const draw = () => {
    const canvas = overlayCanvasRef.current;
    const viewer = viewerRef.current;
    if (!canvas || !viewer) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    const { w: cssW, h: cssH } = cssSizeRef.current;
    ctx.clearRect(0, 0, cssW, cssH);
    if (viewer.world.getItemCount() === 0) {
      setDenseHint(false);
      setHeatmapNote(null);
      warnedNoteRef.current = null;
      heatmapDrawnRef.current = false;
      return;
    }

    const tiled = viewer.world.getItemAt(0);
    // The visible rect in level-0 pixels, read at most once per frame and only when a layer needs it (D-29).
    let viewCache: Level0Rect | null = null;
    const visibleLevel0 = (): Level0Rect => {
      viewCache ??= tiled.viewportToImageRectangle(viewer.viewport.getBounds(true));
      return viewCache;
    };

    // Helper: level-0 rect -> container pixel rect.
    const imgToContainer = (x0: number, y0: number, w: number, h: number) => {
      const vp1 = tiled.imageToViewportCoordinates(x0, y0);
      const vp2 = tiled.imageToViewportCoordinates(x0 + w, y0 + h);
      const px1 = viewer.viewport.pixelFromPoint(vp1, true);
      const px2 = viewer.viewport.pixelFromPoint(vp2, true);
      return {
        x: Math.min(px1.x, px2.x),
        y: Math.min(px1.y, px2.y),
        w: Math.abs(px2.x - px1.x),
        h: Math.abs(px2.y - px1.y),
      };
    };

    // Heatmap first (D-28): one smoothing-free drawImage of the visible cell sub-rectangle, no per-cell work.
    let note: HeatmapNote | null = null;
    if (heatmap) {
      const { image, grid, opacity } = heatmap;
      const size = imageSize(image);
      if (viewer.viewport.getRotation() !== 0) {
        note = "rotated";
      } else if (size && (size.w !== grid.cols || size.h !== grid.rows)) {
        note = "size_mismatch";
        if (warnedNoteRef.current !== "size_mismatch") {
          console.warn(
            `Heatmap image is ${size.w} x ${size.h} but the grid is ${grid.cols} x ${grid.rows}; the heatmap is not drawn.`,
          );
        }
      } else {
        const cells = visibleCellRect(grid, visibleLevel0());
        if (cells) {
          const d = imgToContainer(
            grid.origin_x + cells.sx * grid.cell_w,
            grid.origin_y + cells.sy * grid.cell_h,
            cells.sw * grid.cell_w,
            cells.sh * grid.cell_h,
          );
          ctx.imageSmoothingEnabled = false;
          ctx.globalAlpha = opacity;
          try {
            ctx.drawImage(image, cells.sx, cells.sy, cells.sw, cells.sh, d.x, d.y, d.w, d.h);
          } catch {
            // A broken or detached image source throws InvalidStateError: draw nothing and say so.
            note = "image_error";
          } finally {
            ctx.globalAlpha = 1;
          }
        }
      }
    }
    warnedNoteRef.current = note;
    heatmapDrawnRef.current = heatmap != null && note === null;
    setHeatmapNote(note);

    // Draw patch grid. The visible rect is converted to level-0 once per frame and the grid is culled there with
    // four comparisons per patch (D-29); only the visible patches are converted to screen space.
    let dense = false;
    if (showPatchGrid && patchGrid && level0Rects.length > 0) {
      const visible = cullRects(level0Rects, visibleLevel0());
      dense = visible.length > MAX_RENDER;
      const drawCount = Math.min(visible.length, MAX_RENDER);
      ctx.lineWidth = 1;
      for (let k = 0; k < drawCount; k++) {
        const i = visible[k];
        const rect = level0Rects[i];
        const r = imgToContainer(rect.x, rect.y, rect.width, rect.height);
        ctx.strokeStyle = patchGrid[i].accepted ? "rgba(90, 207, 138, 0.6)" : "rgba(229, 101, 107, 0.3)";
        ctx.strokeRect(r.x, r.y, r.w, r.h);
      }
    }
    setDenseHint(dense);

    // Top-k outlines (D-31): at most MAX_OUTLINES rects, two passes so every dark underlay lies below every ring.
    // Edges are snapped to device pixels so 1.5 px rings stay crisp at any devicePixelRatio.
    if (highlights && highlights.length > 0) {
      const dpr = window.devicePixelRatio || 1;
      const snap = (v: number) => Math.round(v * dpr) / dpr;
      const count = Math.min(highlights.length, MAX_OUTLINES);
      const boxes: Array<{ x: number; y: number; w: number; h: number; rank: number; focused: boolean }> = [];
      for (let i = 0; i < count; i++) {
        const hl = highlights[i];
        const r = imgToContainer(hl.x, hl.y, hl.w, hl.h);
        const left = snap(r.x);
        const top = snap(r.y);
        const box = {
          x: left,
          y: top,
          w: snap(r.x + r.w) - left,
          h: snap(r.y + r.h) - top,
          rank: hl.rank,
          focused: hl.focused === true,
        };
        // CR-FE-02: a box that does not intersect the canvas gets neither strokes nor a label (the label clamp would
        // otherwise pin a ghost chip on the canvas edge). Strict inequalities on the snapped box, so a box that only
        // touches an edge is not visible; the clamp below applies to partially visible boxes only.
        if (box.x + box.w > 0 && box.y + box.h > 0 && box.x < cssW && box.y < cssH) boxes.push(box);
      }
      ctx.strokeStyle = OUTLINE_UNDERLAY;
      for (const b of boxes) {
        ctx.lineWidth = b.focused ? 6 : 4;
        ctx.strokeRect(b.x, b.y, b.w, b.h);
      }
      for (const b of boxes) {
        if (b.focused) {
          ctx.strokeStyle = ACCENT;
          ctx.lineWidth = 3;
          ctx.strokeRect(b.x, b.y, b.w, b.h);
          // Dashed ring 4 px outside the rect: the black underlay carries it over bright cells.
          ctx.setLineDash([4, 3]);
          ctx.strokeStyle = OUTLINE_RING;
          ctx.lineWidth = 1.5;
          ctx.strokeRect(b.x - 4, b.y - 4, b.w + 8, b.h + 8);
          ctx.setLineDash([]);
        } else {
          ctx.strokeStyle = OUTLINE_RING;
          ctx.lineWidth = 1.5;
          ctx.strokeRect(b.x, b.y, b.w, b.h);
        }
      }
      // Rank labels only where the rect is wide enough to carry one, clamped inside the canvas.
      let fontSet = false;
      for (const b of boxes) {
        if (b.w < 24) continue;
        if (!fontSet) {
          if (fontFamilyRef.current === null) {
            const el = containerRef.current;
            fontFamilyRef.current = (el && getComputedStyle(el).fontFamily) || "sans-serif";
          }
          ctx.font = `600 11px ${fontFamilyRef.current}`;
          ctx.textBaseline = "top";
          fontSet = true;
        }
        const label = String(b.rank);
        const pw = ctx.measureText(label).width + 8;
        const ph = 11 + 8;
        const px = Math.min(Math.max(b.x, 0), Math.max(0, cssW - pw));
        const py = Math.min(Math.max(b.y, 0), Math.max(0, cssH - ph));
        ctx.fillStyle = "rgba(0,0,0,0.75)";
        ctx.fillRect(px, py, pw, ph);
        ctx.fillStyle = "#ffffff";
        ctx.fillText(label, px + 4, py + 4);
      }
    }

    // Draw ROI rectangle.
    if (roi) {
      const r = imgToContainer(roi.x, roi.y, roi.width, roi.height);
      ctx.strokeStyle = "#4aa3df";
      ctx.lineWidth = 2;
      ctx.strokeRect(r.x, r.y, r.w, r.h);
      ctx.fillStyle = "rgba(74, 163, 223, 0.08)";
      ctx.fillRect(r.x, r.y, r.w, r.h);
    }
  };
  drawRef.current = draw;

  // Redraw overlay when data changes.
  useEffect(() => {
    drawRef.current();
  }, [roi, patchGrid, showPatchGrid, heatmap, highlights, status]);

  // --- focus a region from outside the viewer (D-31) -------------------------
  // A new nonce fits the viewport to the 4x expanded, slide-clamped rectangle. The fit waits for an open slide, and the
  // handled-nonce ref keeps later renders (or the status change when the slide finishes opening) from refitting.
  useEffect(() => {
    if (!focusRegion || handledFocusNonceRef.current === focusRegion.nonce) return;
    const viewer = viewerRef.current;
    if (!viewer || viewer.world.getItemCount() === 0) return;
    handledFocusNonceRef.current = focusRegion.nonce;
    const tiled = viewer.world.getItemAt(0);
    const size = tiled.getContentSize();
    const r = expandRect(focusRegion, FOCUS_EXPANSION, { width: size.x, height: size.y });
    const reduceMotion =
      typeof window.matchMedia === "function" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    viewer.viewport.fitBounds(
      tiled.imageToViewportRectangle(new OpenSeadragon.Rect(r.x, r.y, r.width, r.height)),
      reduceMotion,
    );
  }, [focusRegion, status]);

  // --- hover tooltip (D-30) -----------------------------------------------------
  // Active only in navigate mode with a heatmap. pointermove is throttled to one resolve per animation frame; the
  // tooltip state (hence the DOM) changes only when the hovered text changes, and clears on leave, drag, an empty
  // cell, or a heatmap that was not drawn.
  const hoverActive = interactionMode === "navigate" && heatmap != null;
  useEffect(() => {
    const el = containerRef.current;
    if (!el || !hoverActive) {
      setTooltip(null);
      return;
    }
    let raf = 0;
    let pending: { cx: number; cy: number } | null = null;
    const cancel = () => {
      pending = null;
      if (raf) {
        cancelAnimationFrame(raf);
        raf = 0;
      }
    };
    const resolve = () => {
      raf = 0;
      const p = pending;
      pending = null;
      const viewer = viewerRef.current;
      if (!p || !viewer || viewer.world.getItemCount() === 0 || !heatmapDrawnRef.current) {
        setTooltip(null);
        return;
      }
      const box = el.getBoundingClientRect();
      const x = p.cx - box.left;
      const y = p.cy - box.top;
      const tiled = viewer.world.getItemAt(0);
      const point = tiled.viewportToImageCoordinates(
        viewer.viewport.pointFromPixel(new OpenSeadragon.Point(x, y), true),
      );
      const text = heatmapTooltipRef.current?.({ x: point.x, y: point.y }) ?? null;
      if (text === null) {
        setTooltip(null);
        return;
      }
      setTooltip((prev) => (prev && prev.text === text ? prev : { text, x, y, w: box.width, h: box.height }));
    };
    const onMove = (e: PointerEvent) => {
      if (e.buttons !== 0) {
        // A button is down: a drag-pan has started, so the tooltip goes away until the pointer is released.
        cancel();
        setTooltip(null);
        return;
      }
      pending = { cx: e.clientX, cy: e.clientY };
      if (!raf) raf = requestAnimationFrame(resolve);
    };
    const onLeave = () => {
      cancel();
      setTooltip(null);
    };
    el.addEventListener("pointermove", onMove);
    el.addEventListener("pointerleave", onLeave);
    return () => {
      cancel();
      el.removeEventListener("pointermove", onMove);
      el.removeEventListener("pointerleave", onLeave);
    };
  }, [hoverActive]);

  // --- gesture settings based on mode ---------------------------------------
  useEffect(() => {
    const viewer = viewerRef.current;
    if (!viewer) return;
    // In ROI mode, disable panning to allow drag selection.
    // gestureSettingsMouse exists at runtime but isn't in the type defs.
    const v = viewer as unknown as { gestureSettingsMouse?: { dragToPan: boolean } };
    if (v.gestureSettingsMouse) {
      v.gestureSettingsMouse.dragToPan = interactionMode === "navigate";
    }
  }, [interactionMode]);

  return (
    <div className="wsi-viewer" data-testid="wsi-viewer">
      <div
        ref={containerRef}
        className="wsi-viewer__canvas"
        onClick={handleCanvasClick}
        onMouseDown={handleCanvasMouseDown}
        onMouseMove={handleCanvasMouseMove}
        onMouseUp={handleCanvasMouseUp}
        data-testid="wsi-canvas"
      />
      <canvas ref={overlayCanvasRef} className="wsi-viewer__overlay" data-testid="wsi-overlay" />
      {tooltip && (
        <div
          className="wsi-viewer__tooltip"
          data-testid="heatmap-tooltip"
          style={{
            ...(tooltip.w - tooltip.x < TIP_FLIP_X
              ? { right: tooltip.w - tooltip.x + TIP_OFFSET_X }
              : { left: tooltip.x + TIP_OFFSET_X }),
            ...(tooltip.h - tooltip.y < TIP_FLIP_Y
              ? { bottom: tooltip.h - tooltip.y + TIP_OFFSET_Y }
              : { top: tooltip.y + TIP_OFFSET_Y }),
          }}
        >
          {tooltip.text}
        </div>
      )}
      <div className="wsi-viewer__hud" data-testid="wsi-hud">
        {heatmap && (
          <>
            <span
              className="wsi-viewer__caption-chip"
              aria-hidden="true"
              style={{ background: `linear-gradient(to right, ${(heatmap.legend?.length ? heatmap.legend : VIRIDIS_STOPS).join(", ")})` }}
            />
            <span className="wsi-viewer__caption" data-testid="heatmap-caption">{heatmap.caption}</span>
            {heatmap.synthetic && (
              <span className="wsi-viewer__badge--synthetic" data-testid="heatmap-synthetic-watermark">
                {heatmap.syntheticLabel}
              </span>
            )}
          </>
        )}
        {heatmap && heatmapNote && (
          <span className="wsi-viewer__note" data-testid="viewer-heatmap-note" data-note={heatmapNote}>
            {t(HEATMAP_NOTE_KEY[heatmapNote])}
          </span>
        )}
        {denseHint && (
          <span className="wsi-viewer__note" data-testid="viewer-grid-dense-hint">
            {t("viewer.grid_dense_hint")}
          </span>
        )}
        {status === "loading" && <span className="muted">{t("viewer.opening")}</span>}
        {status === "error" && <span className="error" data-testid="viewer-error">{errorMsg}</span>}
        {status === "ready" && (
          <>
            {zoom !== null && (
              <span>{t("viewer.zoom", { zoom: formatNumber(zoom, lang, { fractionDigits: 2, grouping: false }) })}</span>
            )}
            {interactionMode === "roi" && <span className="wsi-viewer__mode">{t("viewer.roi_mode")}</span>}
            {coords && interactionMode === "navigate" && (
              <span data-testid="coord-readout">{t("viewer.coord_readout", { x: coords.x, y: coords.y })}</span>
            )}
            {interactionMode === "navigate" && !coords && <span className="muted">{t("viewer.click_hint")}</span>}
          </>
        )}
        {status === "idle" && <span className="muted">{t("viewer.no_slide")}</span>}
      </div>
    </div>
  );
}
