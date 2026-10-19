import { useCallback, useEffect, useRef, useState } from "react";
import OpenSeadragon from "openseadragon";
import { buildDziUrl } from "../../services/api";
import type { PatchRecordSummary, ROISpec } from "../../services/api";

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
}: WSIViewerProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const overlayCanvasRef = useRef<HTMLCanvasElement>(null);
  const viewerRef = useRef<OpenSeadragon.Viewer | null>(null);
  // The draw function is reassigned on every render so OSD handlers registered once never run a stale closure (D-25).
  const drawRef = useRef<() => void>(() => undefined);
  // Overlay canvas size in CSS pixels; the backing store is cssSize * devicePixelRatio (D-27).
  const cssSizeRef = useRef({ w: 0, h: 0 });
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
    const onUpdateViewport = () => drawRef.current();
    const onResize = () => {
      sizeCanvas();
      drawRef.current();
    };
    viewer.addHandler("zoom", onViewportChange);
    viewer.addHandler("pan", onViewportChange);
    viewer.addHandler("update-viewport", onUpdateViewport);
    viewer.addHandler("resize", onResize);

    return () => {
      if (raf) cancelAnimationFrame(raf);
      viewer.removeHandler("zoom", onViewportChange);
      viewer.removeHandler("pan", onViewportChange);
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

    const onOpen = () => setStatus("ready");
    const onOpenFailed = (event: OpenSeadragon.ViewerEvent) => {
      const msg = (event as { message?: string }).message ?? "Failed to open slide.";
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
  }, [slideId]);

  // --- tissue mask overlay --------------------------------------------------
  useEffect(() => {
    const viewer = viewerRef.current;
    if (!viewer || !slideId) return;
    if (viewer.world.getItemCount() === 0) return;

    // Clear previous overlay.
    viewer.clearOverlays();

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

    return () => {
      viewer.removeOverlay(img);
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
    if (viewer.world.getItemCount() === 0) return;

    const tiled = viewer.world.getItemAt(0);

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

    // Draw ROI rectangle.
    if (roi) {
      const r = imgToContainer(roi.x, roi.y, roi.width, roi.height);
      ctx.strokeStyle = "#4aa3df";
      ctx.lineWidth = 2;
      ctx.strokeRect(r.x, r.y, r.w, r.h);
      ctx.fillStyle = "rgba(74, 163, 223, 0.08)";
      ctx.fillRect(r.x, r.y, r.w, r.h);
    }

    // Draw patch grid (viewport-aware: only visible patches).
    if (showPatchGrid && patchGrid && patchGrid.length > 0) {
      // Limit rendering to avoid performance issues.
      const MAX_RENDER = 2000;
      let rendered = 0;
      for (let i = 0; i < patchGrid.length && rendered < MAX_RENDER; i++) {
        const p = patchGrid[i];
        const r = imgToContainer(p.x_level0, p.y_level0, p.width_level0, p.height_level0);
        // Skip if outside viewport.
        if (r.x + r.w < 0 || r.x > cssW || r.y + r.h < 0 || r.y > cssH) continue;
        ctx.strokeStyle = p.accepted ? "rgba(90, 207, 138, 0.6)" : "rgba(229, 101, 107, 0.3)";
        ctx.lineWidth = 1;
        ctx.strokeRect(r.x, r.y, r.w, r.h);
        rendered++;
      }
    }
  };
  drawRef.current = draw;

  // Redraw overlay when data changes.
  useEffect(() => {
    drawRef.current();
  }, [roi, patchGrid, showPatchGrid, status]);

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
      <div className="wsi-viewer__hud" data-testid="wsi-hud">
        {status === "loading" && <span className="muted">Opening slide…</span>}
        {status === "error" && <span className="error" data-testid="viewer-error">{errorMsg}</span>}
        {status === "ready" && (
          <>
            {zoom !== null && <span>zoom {zoom.toFixed(2)}×</span>}
            {interactionMode === "roi" && <span className="wsi-viewer__mode">ROI mode</span>}
            {coords && interactionMode === "navigate" && (
              <span data-testid="coord-readout">img ({coords.x}, {coords.y}) px</span>
            )}
            {interactionMode === "navigate" && !coords && <span className="muted">click for pixel coords</span>}
          </>
        )}
        {status === "idle" && <span className="muted">No slide open.</span>}
      </div>
    </div>
  );
}
