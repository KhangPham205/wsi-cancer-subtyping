import { useCallback, useEffect, useRef, useState } from "react";
import OpenSeadragon from "openseadragon";
import { buildDziUrl } from "../../services/api";

interface WSIViewerProps {
  slideId: string | null;
  onError?: (message: string) => void;
  onZoom?: (zoom: number) => void;
}

type ViewerStatus = "idle" | "loading" | "ready" | "error";

/**
 * Reusable OpenSeadragon-based WSI viewer.
 *
 * Coordinate convention: level-0 image pixels, origin top-left, x right, y down.
 * The viewer instance lives in a ref and is created once; slide changes open a
 * new DZI source without recreating the viewer. StrictMode-safe: the init effect
 * cleanup calls `viewer.destroy()` so double-mounting leaves no duplicate.
 */
export function WSIViewer({ slideId, onError, onZoom }: WSIViewerProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const viewerRef = useRef<OpenSeadragon.Viewer | null>(null);
  // Keep callback refs stable so the init effect never re-runs.
  const onErrorRef = useRef(onError);
  const onZoomRef = useRef(onZoom);
  onErrorRef.current = onError;
  onZoomRef.current = onZoom;

  const [status, setStatus] = useState<ViewerStatus>("idle");
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [coords, setCoords] = useState<{ x: number; y: number } | null>(null);
  const [zoom, setZoom] = useState<number | null>(null);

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
    viewer.addHandler("zoom", onViewportChange);
    viewer.addHandler("pan", onViewportChange);

    return () => {
      if (raf) cancelAnimationFrame(raf);
      viewer.removeHandler("zoom", onViewportChange);
      viewer.removeHandler("pan", onViewportChange);
      viewer.destroy();
      viewerRef.current = null;
    };
  }, []);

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

  // --- click → level-0 image pixel coordinates ------------------------------
  const handleCanvasClick = useCallback((e: React.MouseEvent<HTMLDivElement>) => {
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
  }, []);

  return (
    <div className="wsi-viewer" data-testid="wsi-viewer">
      <div
        ref={containerRef}
        className="wsi-viewer__canvas"
        onClick={handleCanvasClick}
        data-testid="wsi-canvas"
      />
      <div className="wsi-viewer__hud" data-testid="wsi-hud">
        {status === "loading" && <span className="muted">Opening slide…</span>}
        {status === "error" && <span className="error" data-testid="viewer-error">{errorMsg}</span>}
        {status === "ready" && (
          <>
            {zoom !== null && <span>zoom {zoom.toFixed(2)}×</span>}
            {coords ? (
              <span data-testid="coord-readout">img ({coords.x}, {coords.y}) px</span>
            ) : (
              <span className="muted">click for pixel coords</span>
            )}
          </>
        )}
        {status === "idle" && <span className="muted">No slide open.</span>}
      </div>
    </div>
  );
}
