import { describe, expect, it } from "vitest";
import { en } from "../../i18n/en";
import type { TranslateFn } from "../../i18n/I18nProvider";
import { vi as viMessages } from "../../i18n/vi";
import {
  buildCellLookup,
  cellAt,
  cellToLevel0,
  cullRects,
  expandRect,
  formatHover,
  hoverHit,
  visibleCellRect,
} from "./heatmapLayer";
import type { HeatmapGrid, Level0Rect } from "./heatmapLayer";

/** A 10 x 6 grid of 256 px cells whose origin is offset by (100, 50) inside a 4000 x 2000 slide. */
const GRID: HeatmapGrid = {
  origin_x: 100,
  origin_y: 50,
  cell_w: 256,
  cell_h: 256,
  cols: 10,
  rows: 6,
  level0_width: 4000,
  level0_height: 2000,
  footprint_w: 256,
  footprint_h: 256,
  overlap: false,
};

const GRID_END_X = GRID.origin_x + GRID.cols * GRID.cell_w; // 2660, exclusive
const GRID_END_Y = GRID.origin_y + GRID.rows * GRID.cell_h; // 1586, exclusive

describe("visibleCellRect", () => {
  it("visibleCellRect whole grid", () => {
    expect(visibleCellRect(GRID, { x: 0, y: 0, width: 4000, height: 2000 })).toEqual({ sx: 0, sy: 0, sw: 10, sh: 6 });
  });

  it("returns integer cell units with floored start and ceiled end", () => {
    // x from 100 + 2.5 cells to 100 + 5.1 cells; y from 50 + 1.2 cells to 50 + 1.3 cells.
    const rect = visibleCellRect(GRID, {
      x: GRID.origin_x + 2.5 * 256,
      y: GRID.origin_y + 1.2 * 256,
      width: 2.6 * 256,
      height: 0.1 * 256,
    });
    expect(rect).toEqual({ sx: 2, sy: 1, sw: 4, sh: 1 });
  });

  it("clamps sub-cell view at extreme zoom", () => {
    const rect = visibleCellRect(GRID, { x: 100 + 3 * 256 + 40, y: 50 + 2 * 256 + 60, width: 5, height: 7 });
    expect(rect).toEqual({ sx: 3, sy: 2, sw: 1, sh: 1 });
  });

  it("null outside grid", () => {
    expect(visibleCellRect(GRID, { x: -500, y: -500, width: 200, height: 200 })).toBeNull();
    expect(visibleCellRect(GRID, { x: GRID_END_X + 10, y: 100, width: 300, height: 300 })).toBeNull();
    expect(visibleCellRect(GRID, { x: 200, y: GRID_END_Y + 10, width: 300, height: 300 })).toBeNull();
    expect(visibleCellRect(GRID, { x: 0, y: 0, width: 100, height: 4000 })).toBeNull(); // ends exactly at the origin
  });

  it("clamps a partially overlapping view to the grid", () => {
    const rect = visibleCellRect(GRID, { x: GRID_END_X - 300, y: -200, width: 1000, height: 400 });
    expect(rect).toEqual({ sx: 8, sy: 0, sw: 2, sh: 1 });
  });
});

describe("cellAt", () => {
  it("cellAt edges exclusive", () => {
    expect(cellAt(GRID, GRID.origin_x, GRID.origin_y)).toBe(0);
    expect(cellAt(GRID, GRID_END_X - 1, GRID.origin_y)).toBe(9);
    expect(cellAt(GRID, GRID_END_X, GRID.origin_y)).toBeNull();
    expect(cellAt(GRID, GRID.origin_x, GRID_END_Y)).toBeNull();
    expect(cellAt(GRID, GRID_END_X - 1, GRID_END_Y - 1)).toBe(GRID.cols * GRID.rows - 1);
    expect(cellAt(GRID, GRID.origin_x - 1, GRID.origin_y)).toBeNull();
    expect(cellAt(GRID, GRID.origin_x, GRID.origin_y - 1)).toBeNull();
  });

  it("maps a point to row * cols + col", () => {
    expect(cellAt(GRID, 100 + 3 * 256 + 5, 50 + 2 * 256 + 5)).toBe(2 * 10 + 3);
  });
});

describe("cellToLevel0", () => {
  it("overlap grid uses stride area", () => {
    const overlap: HeatmapGrid = { ...GRID, cell_w: 128, cell_h: 128, footprint_w: 256, footprint_h: 256, overlap: true };
    expect(cellToLevel0(overlap, 1 * overlap.cols + 2)).toEqual({
      x: 100 + 2 * 128,
      y: 50 + 1 * 128,
      width: 128,
      height: 128,
    });
    // The point just inside the stride area belongs to the cell, one stride further belongs to the next.
    expect(cellAt(overlap, 100 + 2 * 128 + 127, 50 + 128)).toBe(overlap.cols + 2);
    expect(cellAt(overlap, 100 + 3 * 128, 50 + 128)).toBe(overlap.cols + 3);
  });
});

describe("buildCellLookup", () => {
  it("buildCellLookup empty = -1", () => {
    const lookup = buildCellLookup([], 10, 6);
    expect(lookup).toBeInstanceOf(Int32Array);
    expect(lookup.length).toBe(60);
    expect(Array.from(lookup).every((v) => v === -1)).toBe(true);
  });

  it("stores the patch index at the occupied cell and ignores out-of-range cells", () => {
    const lookup = buildCellLookup([5, 17, 59, 60, -1, 2.5], 10, 6);
    expect(lookup[5]).toBe(0);
    expect(lookup[17]).toBe(1);
    expect(lookup[59]).toBe(2);
    expect(lookup.length).toBe(60);
    expect(Array.from(lookup).filter((v) => v !== -1)).toHaveLength(3);
  });

  it("returns an empty lookup for a degenerate grid", () => {
    expect(buildCellLookup([1, 2], 0, 6).length).toBe(0);
    expect(buildCellLookup([1, 2], -3, 6).length).toBe(0);
  });
});

describe("cullRects", () => {
  it("cullRects level-0 filter", () => {
    const view: Level0Rect = { x: 1000, y: 1000, width: 500, height: 500 };
    const rects: Level0Rect[] = [
      { x: 0, y: 0, width: 100, height: 100 }, // 0: fully outside (left/top)
      { x: 1100, y: 1100, width: 100, height: 100 }, // 1: fully inside
      { x: 950, y: 1200, width: 100, height: 100 }, // 2: partially visible (left edge)
      { x: 1450, y: 1450, width: 200, height: 200 }, // 3: partially visible (bottom-right corner)
      { x: 1600, y: 1100, width: 100, height: 100 }, // 4: fully outside (right)
      { x: 1100, y: 900, width: 100, height: 99 }, // 5: ends above the view
      { x: 900, y: 1100, width: 100, height: 100 }, // 6: touches the left edge, zero overlap
    ];
    expect(cullRects(rects, view)).toEqual([1, 2, 3]);
  });

  it("returns an empty list for no rects", () => {
    expect(cullRects([], { x: 0, y: 0, width: 10, height: 10 })).toEqual([]);
  });
});

describe("expandRect", () => {
  const slide = { width: 1000, height: 1000 };

  it("expandRect x4 clamped", () => {
    const out = expandRect({ x: 10, y: 10, width: 100, height: 100 }, 4, slide);
    expect(out.width).toBe(400);
    expect(out.height).toBe(400);
    expect(out.x).toBeGreaterThanOrEqual(0);
    expect(out.y).toBeGreaterThanOrEqual(0);
    expect(out.x + out.width).toBeLessThanOrEqual(1000);
    expect(out.y + out.height).toBeLessThanOrEqual(1000);
    expect(out).toEqual({ x: 0, y: 0, width: 400, height: 400 });
  });

  it("keeps the centre when the expanded rect fits", () => {
    const out = expandRect({ x: 450, y: 450, width: 100, height: 100 }, 4, slide);
    expect(out).toEqual({ x: 300, y: 300, width: 400, height: 400 });
  });

  it("clamps at the far edge and never exceeds the slide", () => {
    expect(expandRect({ x: 900, y: 900, width: 100, height: 100 }, 4, slide)).toEqual({
      x: 600,
      y: 600,
      width: 400,
      height: 400,
    });
    expect(expandRect({ x: 0, y: 0, width: 600, height: 300 }, 4, slide)).toEqual({
      x: 0,
      y: 0,
      width: 1000,
      height: 1000,
    });
  });
});

describe("hoverHit and formatHover", () => {
  // Patch 0 sits in cell 5, patch 1 in cell 17 (not drawn), cell 30 is empty.
  const lookup = buildCellLookup([5, 17], 10, 6);
  const data = {
    rank: [1, 2],
    value: [0.00775, 0.004],
    drawn: (patchIndex: number) => patchIndex === 0,
    kind: "attention" as const,
  };
  const inCell = (cell: number) => ({
    x: GRID.origin_x + (cell % 10) * 256 + 10,
    y: GRID.origin_y + Math.floor(cell / 10) * 256 + 10,
  });

  it("hoverHit returns null outside drawn cells", () => {
    expect(hoverHit(GRID, lookup, inCell(17), data)).toBeNull(); // occupied but outside the top-% mask
    expect(hoverHit(GRID, lookup, inCell(30), data)).toBeNull(); // empty cell
    expect(hoverHit(GRID, lookup, { x: -10, y: -10 }, data)).toBeNull(); // outside the grid
    expect(hoverHit(GRID, lookup, inCell(5), data)).toEqual({ rank: 1, n: 2, value: 0.00775, kind: "attention" });
  });

  it("hoverHit ignores a non-finite value instead of throwing later", () => {
    const bad = { ...data, value: [Number.NaN, 0.1] };
    expect(hoverHit(GRID, lookup, inCell(5), bad)).toBeNull();
  });

  const tEn: TranslateFn = (key, vars) =>
    Object.entries(vars ?? {}).reduce((acc, [k, v]) => acc.replace(`{${k}}`, String(v)), en[key]);
  const tVi: TranslateFn = (key, vars) =>
    Object.entries(vars ?? {}).reduce((acc, [k, v]) => acc.replace(`{${k}}`, String(v)), viMessages[key]);

  it("formatHover uses significant digits", () => {
    const hit = { rank: 1, n: 1234, value: 0.00775, kind: "attention" as const };
    const textEn = formatHover(hit, tEn, "en");
    expect(textEn).toContain("0.00775");
    expect(textEn).toContain("1,234");
    expect(textEn).not.toContain("%");
    const textVi = formatHover(hit, tVi, "vi");
    expect(textVi).toContain("0,00775");
    expect(textVi).not.toContain("%");
    expect(formatHover({ ...hit, value: 0.123456 }, tEn, "en")).toContain("0.123");
  });

  it("formatHover picks the contribution message for contribution hits", () => {
    const text = formatHover({ rank: 3, n: 10, value: 0.5, kind: "contribution" }, tEn, "en");
    expect(text).toBe("Rank 3 of 10 · contribution 0.5");
  });
});
