/**
 * Pure geometry for the viewer heatmap layer (D-28, D-29, D-30, D-31, D-32).
 *
 * Everything here is plain arithmetic on level-0 slide pixels and heatmap cell units. The module reads no
 * browser globals and draws nothing, so the whole coordinate model is unit-tested at its boundaries and the
 * viewer only converts level-0 rectangles to screen pixels and paints them.
 *
 * Conventions (match the backend `attention-summary/1` grid object, D-13):
 * - Level-0 coordinates have a top-left origin; x grows right, y grows down.
 * - Cell (col, row) covers `[origin_x + col * cell_w, origin_x + (col + 1) * cell_w)` horizontally and the same
 *   vertically. The far edge is exclusive, so a point exactly on it belongs to the next cell or to no cell.
 * - A cell index is `row * cols + col`.
 * - On an overlapping patch grid (stride smaller than the footprint) a cell still occupies the stride area
 *   `cell_w x cell_h`, never the footprint, so cells tile the slide without overlap (D-32).
 */

import { formatInteger, formatNumber } from "../../i18n/format";
import type { Lang } from "../../i18n/format";
import type { TranslateFn } from "../../i18n/I18nProvider";

/** The heatmap grid object of the backend `attention-summary/1` response (D-13). */
export interface HeatmapGrid {
  origin_x: number;
  origin_y: number;
  cell_w: number;
  cell_h: number;
  cols: number;
  rows: number;
  level0_width: number;
  level0_height: number;
  footprint_w: number;
  footprint_h: number;
  overlap: boolean;
}

/** An axis-aligned rectangle in level-0 slide pixels. */
export interface Level0Rect {
  x: number;
  y: number;
  width: number;
  height: number;
}

/** A sub-rectangle of the heatmap image in integer cell units: start column/row and column/row counts. */
export interface CellRect {
  sx: number;
  sy: number;
  sw: number;
  sh: number;
}

function clamp(v: number, lo: number, hi: number): number {
  return Math.min(Math.max(v, lo), hi);
}

/**
 * The cell sub-rectangle covered by a level-0 view rectangle.
 *
 * The start is floored and the end is ceiled, so a partially visible cell is always included and the result is
 * in integer cell units clamped to `[0, cols] x [0, rows]`. A view entirely outside the grid, or one with no
 * extent, returns null. A view smaller than one cell (extreme zoom) lands inside a single cell and therefore
 * yields a 1 x 1 rectangle, never an empty one.
 */
export function visibleCellRect(grid: HeatmapGrid, rect: Level0Rect): CellRect | null {
  const sx = clamp(Math.floor((rect.x - grid.origin_x) / grid.cell_w), 0, grid.cols);
  const ex = clamp(Math.ceil((rect.x + rect.width - grid.origin_x) / grid.cell_w), 0, grid.cols);
  const sy = clamp(Math.floor((rect.y - grid.origin_y) / grid.cell_h), 0, grid.rows);
  const ey = clamp(Math.ceil((rect.y + rect.height - grid.origin_y) / grid.cell_h), 0, grid.rows);
  if (!(ex > sx) || !(ey > sy)) {
    return null;
  }
  return { sx, sy, sw: ex - sx, sh: ey - sy };
}

/**
 * The cell index (`row * cols + col`) containing a level-0 point, or null when the point is outside the grid.
 * The far edge is exclusive: `origin + cols * cell_w` is outside, `origin + cols * cell_w - 1` is the last column.
 */
export function cellAt(grid: HeatmapGrid, x: number, y: number): number | null {
  const fx = (x - grid.origin_x) / grid.cell_w;
  const fy = (y - grid.origin_y) / grid.cell_h;
  if (!(fx >= 0) || !(fy >= 0)) {
    return null;
  }
  const col = Math.floor(fx);
  const row = Math.floor(fy);
  if (col >= grid.cols || row >= grid.rows) {
    return null;
  }
  return row * grid.cols + col;
}

/**
 * The level-0 rectangle of a cell index. It always spans the stride area `cell_w x cell_h`, even when the
 * patch grid overlaps (the footprint is larger than the stride), so neighbouring cells never overlap.
 */
export function cellToLevel0(grid: HeatmapGrid, cell: number): Level0Rect {
  const col = cell % grid.cols;
  const row = Math.floor(cell / grid.cols);
  return {
    x: grid.origin_x + col * grid.cell_w,
    y: grid.origin_y + row * grid.cell_h,
    width: grid.cell_w,
    height: grid.cell_h,
  };
}

/**
 * Cell index -> patch index lookup in O(1): an `Int32Array` of `cols * rows` entries, -1 where no patch sits
 * (`lookup[cells[i]] = i`). Entries outside the array or non-integer are ignored, and a degenerate grid yields
 * an empty array, so a malformed response cannot throw or allocate beyond `cols * rows` (T-10-08-01).
 */
export function buildCellLookup(cells: ArrayLike<number>, cols: number, rows: number): Int32Array {
  const size = cols * rows;
  if (!Number.isInteger(size) || size <= 0) {
    return new Int32Array(0);
  }
  const lookup = new Int32Array(size).fill(-1);
  for (let i = 0; i < cells.length; i++) {
    const cell = cells[i];
    if (Number.isInteger(cell) && cell >= 0 && cell < size) {
      lookup[cell] = i;
    }
  }
  return lookup;
}

/**
 * Indices (ascending, so draw order is preserved) of the rects that intersect the level-0 view (D-29).
 * Four comparisons per rect; rects that only touch the view edge have no area in view and are dropped.
 */
export function cullRects(rects: ReadonlyArray<Level0Rect>, view: Level0Rect): number[] {
  const viewRight = view.x + view.width;
  const viewBottom = view.y + view.height;
  const visible: number[] = [];
  for (let i = 0; i < rects.length; i++) {
    const r = rects[i];
    if (r.x < viewRight && r.x + r.width > view.x && r.y < viewBottom && r.y + r.height > view.y) {
      visible.push(i);
    }
  }
  return visible;
}

/**
 * Grow a rect by `factor` around its centre for the focus fit (D-31). The result never exceeds the slide
 * bounds: where the grown rect would cross an edge it is shifted back inside rather than cropped, so the
 * focus zoom level stays the same near the border.
 */
export function expandRect(r: Level0Rect, factor: number, bounds: { width: number; height: number }): Level0Rect {
  if (!(factor > 0) || !Number.isFinite(factor)) {
    throw new RangeError(`expandRect expects a positive finite factor, got ${String(factor)}.`);
  }
  const width = Math.min(r.width * factor, bounds.width);
  const height = Math.min(r.height * factor, bounds.height);
  const x = clamp(r.x + r.width / 2 - width / 2, 0, bounds.width - width);
  const y = clamp(r.y + r.height / 2 - height / 2, 0, bounds.height - height);
  return { x, y, width, height };
}

/** What a hovered cell shows: the patch's rank among `n` ranked patches and its raw value. */
export interface HoverHit {
  rank: number;
  n: number;
  value: number;
  kind: "attention" | "contribution";
}

/** Per-patch arrays plus the drawn-cell predicate that `hoverHit` reads. All arrays are indexed by patch index. */
export interface HoverData {
  rank: ArrayLike<number>;
  value: ArrayLike<number>;
  /** True when the patch is drawn on the heatmap (inside the top-% mask). */
  drawn: (patchIndex: number) => boolean;
  kind: "attention" | "contribution";
  /** Number of ranked patches; defaults to `rank.length`. */
  n?: number;
}

/**
 * The hover result for a level-0 point, or null unless the point is on a drawn cell (D-30): outside the grid,
 * an empty cell, an occupied cell outside the top-% mask and a patch without a finite rank or value all give null.
 */
export function hoverHit(
  grid: HeatmapGrid,
  lookup: Int32Array,
  point: { x: number; y: number },
  data: HoverData,
): HoverHit | null {
  const cell = cellAt(grid, point.x, point.y);
  if (cell === null || cell >= lookup.length) {
    return null;
  }
  const patchIndex = lookup[cell];
  if (patchIndex < 0 || !data.drawn(patchIndex)) {
    return null;
  }
  const rank = data.rank[patchIndex];
  const value = data.value[patchIndex];
  if (!Number.isFinite(rank) || !Number.isFinite(value)) {
    return null;
  }
  return { rank, n: data.n ?? data.rank.length, value, kind: data.kind };
}

/**
 * The tooltip text for a hover hit. The value is a plain number with three significant digits, never a percent
 * (attention is not a probability, T-10-08-02); rank and count are integers.
 */
export function formatHover(hit: HoverHit, t: TranslateFn, lang: Lang): string {
  const key = hit.kind === "contribution" ? "viewer.tooltip.contribution" : "viewer.tooltip.attention";
  return t(key, {
    rank: formatInteger(hit.rank, lang),
    n: formatInteger(hit.n, lang),
    value: formatNumber(hit.value, lang, { significantDigits: 3 }),
  });
}
