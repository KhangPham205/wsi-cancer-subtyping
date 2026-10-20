import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, renderHook, waitFor } from "@testing-library/react";
import * as api from "../../services/api";
import type { AttentionCells, AttentionSummary, PatchRankEntry } from "../../services/api";
import { useHeatmap } from "./useHeatmap";

const ID = "inf_0123456789abcdef";
const OTHER_ID = "inf_fedcba9876543210";

function entry(rank: number, patchIndex: number, x: number, y: number): PatchRankEntry {
  return {
    rank,
    patch_index: patchIndex,
    patch_id: `p${patchIndex}`,
    x_level0: x,
    y_level0: y,
    width_level0: 100,
    height_level0: 100,
    attention: 0.4 - patchIndex * 0.1,
    rank_pct: rank,
  };
}

// A 4 x 3 grid of 100 px cells; four patches sit in cells 0, 1, 5 and 10 (ranks 1..4 by patch index).
const summary = {
  schema_version: "attention-summary/1",
  inference_id: ID,
  patch_count: 4,
  grid: {
    origin_x: 0,
    origin_y: 0,
    cell_w: 100,
    cell_h: 100,
    cols: 4,
    rows: 3,
    level0_width: 400,
    level0_height: 300,
    footprint_w: 100,
    footprint_h: 100,
    overlap: false,
  },
  layers: ["attention", "contribution:LUAD"],
  has_class_contribution: true,
  top_k: [entry(1, 0, 0, 0), entry(2, 1, 100, 0)],
} as unknown as AttentionSummary;

const cells: AttentionCells = {
  schema_version: "attention-cells/1",
  layer: "attention",
  n: 4,
  cols: 4,
  rows: 3,
  cell: [0, 1, 5, 10],
  rank: [1, 2, 3, 4],
  value: [0.4, 0.3, 0.2, 0.1],
};

// ---- Image stand-ins (jsdom never loads images) ------------------------------------------------

const created: FakeImage[] = [];
let decodeImpl: () => Promise<void> = () => Promise.resolve();

class FakeImage {
  src = "";
  onload: (() => void) | null = null;
  onerror: (() => void) | null = null;
  decode = vi.fn(() => decodeImpl());
  constructor() {
    created.push(this);
  }
}

class FakeImageWithoutDecode {
  src = "";
  onload: (() => void) | null = null;
  onerror: (() => void) | null = null;
  decode = undefined;
  constructor() {
    created.push(this as unknown as FakeImage);
  }
}

beforeEach(() => {
  created.length = 0;
  decodeImpl = () => Promise.resolve();
  vi.stubGlobal("Image", FakeImage);
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

function setup(initial: { inferenceId: string | null; summary: AttentionSummary | null } = { inferenceId: ID, summary }) {
  return renderHook((props: { inferenceId: string | null; summary: AttentionSummary | null }) => useHeatmap(props.inferenceId, props.summary), {
    initialProps: initial,
  });
}

describe("useHeatmap", () => {
  it("default off: initial state, no Image and no cells request", () => {
    const cellsSpy = vi.spyOn(api, "fetchAttentionCells");
    const { result } = setup();
    expect(result.current.state).toEqual({
      enabled: false,
      layer: "attention",
      norm: "rank",
      topPct: 100,
      opacity: 0.5,
      showOutlines: true,
    });
    expect(result.current.image).toBeNull();
    expect(result.current.imageStatus).toBe("idle");
    expect(created).toHaveLength(0);
    expect(cellsSpy).not.toHaveBeenCalled();
    expect(result.current.tooltip({ x: 50, y: 50 })).toBeNull();
  });

  it("stays off and loads nothing when settings change while disabled", () => {
    const cellsSpy = vi.spyOn(api, "fetchAttentionCells");
    const { result } = setup();
    act(() => {
      result.current.setTopPct(10);
      result.current.setLayer("contribution:LUAD");
      result.current.setOpacity(0.9);
    });
    expect(result.current.state.enabled).toBe(false);
    expect(created).toHaveLength(0);
    expect(cellsSpy).not.toHaveBeenCalled();
  });

  it("decodes and loads cells only while enabled", async () => {
    const cellsSpy = vi.spyOn(api, "fetchAttentionCells").mockResolvedValue(cells);
    const { result } = setup();
    act(() => result.current.setEnabled(true));
    expect(result.current.imageStatus).toBe("loading");
    await waitFor(() => expect(result.current.imageStatus).toBe("ready"));

    expect(created).toHaveLength(1);
    expect(created[0].src).toBe(api.heatmapPngUrl(ID, { layer: "attention", norm: "rank", topPct: 100 }));
    expect(created[0].decode).toHaveBeenCalledTimes(1);
    expect(result.current.image).toBe(created[0]);
    await waitFor(() => expect(cellsSpy).toHaveBeenCalledTimes(1));
    expect(cellsSpy).toHaveBeenCalledWith(ID, "attention");

    act(() => result.current.setEnabled(false));
    expect(result.current.imageStatus).toBe("idle");
    expect(result.current.image).toBeNull();
    act(() => {
      result.current.setLayer("contribution:LUAD");
      result.current.setTopPct(20);
    });
    expect(created).toHaveLength(1);
    expect(cellsSpy).toHaveBeenCalledTimes(1);
  });

  it("falls back to onload when Image.decode is absent", async () => {
    vi.stubGlobal("Image", FakeImageWithoutDecode);
    vi.spyOn(api, "fetchAttentionCells").mockResolvedValue(cells);
    const { result } = setup();
    act(() => result.current.setEnabled(true));
    expect(result.current.imageStatus).toBe("loading");
    expect(created).toHaveLength(1);
    act(() => created[0].onload?.());
    expect(result.current.imageStatus).toBe("ready");
    expect(result.current.image).toBe(created[0]);
    await act(async () => undefined); // let the mocked cells response settle inside act
  });

  it("contribution layers request the rank norm because the backend ignores it for them", async () => {
    vi.spyOn(api, "fetchAttentionCells").mockResolvedValue(cells);
    const { result } = setup();
    act(() => {
      result.current.setLayer("contribution:LUAD");
      result.current.setNorm("linear");
      result.current.setEnabled(true);
    });
    await waitFor(() => expect(result.current.imageStatus).toBe("ready"));
    expect(created[0].src).toBe(api.heatmapPngUrl(ID, { layer: "contribution:LUAD", norm: "rank", topPct: 100 }));
    expect(result.current.state.norm).toBe("linear");
  });

  it("resets enabled and layer when the inference changes, keeping opacity", async () => {
    vi.spyOn(api, "fetchAttentionCells").mockResolvedValue(cells);
    const { result, rerender } = setup();
    act(() => {
      result.current.setLayer("contribution:LUAD");
      result.current.setOpacity(0.8);
      result.current.setEnabled(true);
    });
    await waitFor(() => expect(result.current.imageStatus).toBe("ready"));
    expect(created).toHaveLength(1);

    rerender({ inferenceId: OTHER_ID, summary: { ...summary, inference_id: OTHER_ID } as AttentionSummary });
    expect(result.current.state.enabled).toBe(false);
    expect(result.current.state.layer).toBe("attention");
    expect(result.current.state.opacity).toBe(0.8);
    expect(result.current.image).toBeNull();
    // The new inference's image is never requested without the user switching the heatmap on again.
    expect(created).toHaveLength(1);
  });

  it("tooltip only for drawn cells", async () => {
    vi.spyOn(api, "fetchAttentionCells").mockResolvedValue(cells);
    const { result } = setup();
    act(() => {
      result.current.setTopPct(10);
      result.current.setEnabled(true);
    });
    await waitFor(() => expect(result.current.tooltip({ x: 50, y: 50 })).not.toBeNull());

    // rank 1 sits in the top 10 % of 4 patches (ceil(0.4) = 1)
    expect(result.current.tooltip({ x: 50, y: 50 })).toBe("Rank 1 of 4 · attention 0.4");
    // rank 2 is occupied but outside the top 10 %
    expect(result.current.tooltip({ x: 150, y: 50 })).toBeNull();
    // an empty cell and a point outside the grid
    expect(result.current.tooltip({ x: 350, y: 250 })).toBeNull();
    expect(result.current.tooltip({ x: -5, y: 50 })).toBeNull();

    act(() => result.current.setTopPct(100));
    expect(result.current.tooltip({ x: 150, y: 50 })).toBe("Rank 2 of 4 · attention 0.3");

    act(() => result.current.setEnabled(false));
    expect(result.current.tooltip({ x: 50, y: 50 })).toBeNull();
  });

  it("image error state: a decode rejection sets imageStatus error", async () => {
    vi.spyOn(api, "fetchAttentionCells").mockResolvedValue(cells);
    decodeImpl = () => Promise.reject(new Error("decode failed"));
    const { result } = setup();
    act(() => result.current.setEnabled(true));
    await waitFor(() => expect(result.current.imageStatus).toBe("error"));
    expect(result.current.image).toBeNull();
  });

  it("highlights from summary: top_k rects with ranks, empty when outlines are off", () => {
    const { result } = setup();
    expect(result.current.highlights).toEqual([
      { rank: 1, patchIndex: 0, rect: { x: 0, y: 0, width: 100, height: 100 }, focused: false },
      { rank: 2, patchIndex: 1, rect: { x: 100, y: 0, width: 100, height: 100 }, focused: false },
    ]);
    act(() => result.current.setFocused(2));
    expect(result.current.highlights.map((h) => h.focused)).toEqual([false, true]);
    act(() => result.current.setShowOutlines(false));
    expect(result.current.highlights).toEqual([]);
  });

  it("highlights are empty without a summary", () => {
    const { result } = setup({ inferenceId: ID, summary: null });
    expect(result.current.highlights).toEqual([]);
  });

  it("ignores an invalid inference id: nothing is requested even when enabled", () => {
    const cellsSpy = vi.spyOn(api, "fetchAttentionCells");
    const { result } = setup({ inferenceId: null, summary: null });
    act(() => result.current.setEnabled(true));
    expect(created).toHaveLength(0);
    expect(cellsSpy).not.toHaveBeenCalled();
    expect(result.current.imageStatus).toBe("idle");
  });
});
