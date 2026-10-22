/**
 * The heatmap UI state machine (D-39, XAI-03): what the Screening controls edit and the viewer draws.
 *
 * - The heatmap is OFF by default and switches off again, with the layer back on "attention", whenever the selected inference
 *   changes (T-10-18-02). Opacity, scale, top-% and the outline choice are display preferences and survive the change. The
 *   reset happens during render, so an old `enabled: true` never reaches an effect for the new inference.
 * - The PNG is created and decoded, and the per-cell arrays are fetched, only while `enabled` is true and the inference id is valid
 *   (T-10-18-03). Late responses are dropped by cancelled flags; nothing is drawn until the decode has finished (UI E13).
 * - The tooltip is only ever offered for a drawn cell: occupied, inside the top-% mask, and with a finite rank and value (D-30).
 *
 * The geometry (cell lookup, hit test, tooltip text) lives in `wsi-viewer/heatmapLayer.ts`; this hook only wires state to it.
 */

import { useCallback, useEffect, useMemo, useState } from "react";
import { useLang, useT } from "../../i18n";
import { INFERENCE_ID_RE, fetchAttentionCells, heatmapPngUrl } from "../../services/api";
import type { AttentionSummary, HeatmapLayer, HeatmapNorm } from "../../services/api";
import { buildCellLookup, formatHover, hoverHit } from "../wsi-viewer/heatmapLayer";
import type { Level0Rect } from "../wsi-viewer/heatmapLayer";
import { useKeyedResource } from "./useKeyedResource";

export type TopPct = 100 | 50 | 20 | 10;

const TOP_PCTS: readonly TopPct[] = [100, 50, 20, 10];

export interface HeatmapState {
  enabled: boolean;
  layer: HeatmapLayer;
  norm: HeatmapNorm;
  topPct: TopPct;
  opacity: number;
  showOutlines: boolean;
}

export const DEFAULT_HEATMAP_STATE: HeatmapState = {
  enabled: false,
  layer: "attention",
  norm: "rank",
  topPct: 100,
  opacity: 0.5,
  showOutlines: true,
};

export type HeatmapImageStatus = "idle" | "loading" | "ready" | "error";

/** One top-k patch outline for the viewer: its level-0 rectangle, rank and whether the gallery focused it (D-31). */
export interface HeatmapHighlight {
  rank: number;
  patchIndex: number;
  rect: Level0Rect;
  focused: boolean;
}

export interface HeatmapController {
  state: HeatmapState;
  setEnabled: (enabled: boolean) => void;
  setLayer: (layer: HeatmapLayer) => void;
  setNorm: (norm: HeatmapNorm) => void;
  setTopPct: (topPct: TopPct) => void;
  setOpacity: (opacity: number) => void;
  setShowOutlines: (showOutlines: boolean) => void;
  /** Rank of the outline drawn as focused, or null. Reset when the inference changes. */
  setFocused: (rank: number | null) => void;
  /** The decoded heatmap PNG (one pixel per cell), only while it is enabled and ready. */
  image: HTMLImageElement | null;
  imageStatus: HeatmapImageStatus;
  /** Tooltip text for a level-0 point, or null unless the point is on a drawn cell. */
  tooltip: (level0: { x: number; y: number }) => string | null;
  highlights: HeatmapHighlight[];
}

interface LoadedImage {
  url: string;
  image: HTMLImageElement | null;
  error: boolean;
}

const NO_HIGHLIGHTS: HeatmapHighlight[] = [];

function isLayer(value: unknown): value is HeatmapLayer {
  return typeof value === "string" && (value === "attention" || /^contribution:.+/.test(value));
}

export function useHeatmap(inferenceId: string | null | undefined, summary: AttentionSummary | null): HeatmapController {
  const t = useT();
  const [lang] = useLang();
  const [state, setState] = useState<HeatmapState>(DEFAULT_HEATMAP_STATE);
  const [focusedRank, setFocusedRank] = useState<number | null>(null);
  const [trackedId, setTrackedId] = useState(inferenceId);

  // Reset during render (not in an effect): the old enabled flag must never be seen by an effect for the new inference.
  if (trackedId !== inferenceId) {
    setTrackedId(inferenceId);
    setState((s) => (s.enabled || s.layer !== "attention" ? { ...s, enabled: false, layer: "attention" } : s));
    setFocusedRank(null);
  }

  const validId = typeof inferenceId === "string" && INFERENCE_ID_RE.test(inferenceId);
  const active = state.enabled && validId;
  const usableSummary = validId && summary !== null && summary.inference_id === inferenceId ? summary : null;

  // Contribution layers always use a fixed symmetric scale, so the backend ignores the norm: send "rank" for them.
  const url = active
    ? heatmapPngUrl(inferenceId as string, {
        layer: state.layer,
        norm: state.layer === "attention" ? state.norm : "rank",
        topPct: state.topPct,
      })
    : null;

  // PNG lifecycle: create, then decode (or wait for onload where decode is absent), only while enabled.
  const [loaded, setLoaded] = useState<LoadedImage | null>(null);
  useEffect(() => {
    if (url === null) {
      return undefined;
    }
    let cancelled = false;
    const img = new Image();
    const succeed = () => {
      if (!cancelled) {
        setLoaded({ url, image: img, error: false });
      }
    };
    const fail = () => {
      if (!cancelled) {
        setLoaded({ url, image: null, error: true });
      }
    };
    if (typeof img.decode === "function") {
      img.src = url;
      img.decode().then(succeed, fail);
    } else {
      img.onload = succeed;
      img.onerror = fail;
      img.src = url;
    }
    return () => {
      cancelled = true;
      img.onload = null;
      img.onerror = null;
      // A later enable (including a retry after an error) starts from scratch.
      setLoaded(null);
    };
  }, [url]);

  let imageStatus: HeatmapImageStatus = "idle";
  if (url !== null) {
    imageStatus = loaded && loaded.url === url ? (loaded.error ? "error" : "ready") : "loading";
  }
  const image = imageStatus === "ready" && loaded ? loaded.image : null;

  // Per-cell arrays, only while enabled; kept across a switch off/on of the same (inference, layer).
  const cellsKey = active ? `${inferenceId as string}|${state.layer}` : null;
  const { data: cells } = useKeyedResource(cellsKey, () => fetchAttentionCells(inferenceId as string, state.layer));

  const lookup = useMemo(() => {
    if (!active || !cells || !usableSummary) {
      return null;
    }
    // A cells payload that does not match the summary grid is never used for hit testing.
    if (cells.cols !== usableSummary.grid.cols || cells.rows !== usableSummary.grid.rows) {
      return null;
    }
    return buildCellLookup(cells.cell, cells.cols, cells.rows);
  }, [active, cells, usableSummary]);

  const layer = state.layer;
  const topPct = state.topPct;
  const tooltip = useCallback(
    (level0: { x: number; y: number }): string | null => {
      if (!lookup || !cells || !usableSummary) {
        return null;
      }
      const maxRank = Math.ceil((cells.n * topPct) / 100);
      const hit = hoverHit(usableSummary.grid, lookup, level0, {
        rank: cells.rank,
        value: cells.value,
        drawn: (patchIndex) => cells.rank[patchIndex] <= maxRank,
        kind: layer === "attention" ? "attention" : "contribution",
        n: cells.n,
      });
      return hit ? formatHover(hit, t, lang) : null;
    },
    [lookup, cells, usableSummary, topPct, layer, t, lang],
  );

  const highlights = useMemo<HeatmapHighlight[]>(() => {
    if (!state.showOutlines || !usableSummary) {
      return NO_HIGHLIGHTS;
    }
    return usableSummary.top_k.map((p) => ({
      rank: p.rank,
      patchIndex: p.patch_index,
      rect: { x: p.x_level0, y: p.y_level0, width: p.width_level0, height: p.height_level0 },
      focused: p.rank === focusedRank,
    }));
  }, [state.showOutlines, usableSummary, focusedRank]);

  const setEnabled = useCallback((enabled: boolean) => setState((s) => ({ ...s, enabled })), []);
  const setLayer = useCallback((next: HeatmapLayer) => {
    if (isLayer(next)) {
      setState((s) => ({ ...s, layer: next }));
    }
  }, []);
  const setNorm = useCallback((norm: HeatmapNorm) => {
    if (norm === "rank" || norm === "linear") {
      setState((s) => ({ ...s, norm }));
    }
  }, []);
  const setTopPct = useCallback((next: TopPct) => {
    if (TOP_PCTS.includes(next)) {
      setState((s) => ({ ...s, topPct: next }));
    }
  }, []);
  const setOpacity = useCallback((opacity: number) => {
    if (Number.isFinite(opacity)) {
      setState((s) => ({ ...s, opacity: Math.min(Math.max(opacity, 0), 1) }));
    }
  }, []);
  const setShowOutlines = useCallback((showOutlines: boolean) => setState((s) => ({ ...s, showOutlines })), []);
  const setFocused = useCallback((rank: number | null) => setFocusedRank(rank), []);

  return {
    state,
    setEnabled,
    setLayer,
    setNorm,
    setTopPct,
    setOpacity,
    setShowOutlines,
    setFocused,
    image,
    imageStatus,
    tooltip,
    highlights,
  };
}
