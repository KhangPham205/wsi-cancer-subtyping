import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { useEffect } from "react";
import { MemoryRouter } from "react-router-dom";
import { App } from "./App";
import { I18nProvider, LANG_STORAGE_KEY, resetSafetyTextsCache, safetyText } from "./i18n";
import type { AnalysisSelection } from "./features/screening/screeningState";
import {
  INFERENCE_ID,
  analysisStatus,
  attentionSummaryFor,
  safetyTextsFor,
  selectionFor,
  syntheticScreening,
  v0CardView,
} from "./features/screening/fixtures";

/** The latest props the (mocked) viewer received and the selection the (mocked) AnalysisPanel reports. */
const hoisted = vi.hoisted(() => ({
  viewerProps: { current: null as Record<string, unknown> | null },
  selection: { current: null as unknown },
}));

vi.mock("./features/wsi-viewer/WSIViewer", () => ({
  WSIViewer: (props: Record<string, unknown>) => {
    hoisted.viewerProps.current = props;
    return <div data-testid="viewer-mock" />;
  },
}));

vi.mock("./features/analysis/AnalysisPanel", () => ({
  AnalysisPanel: ({
    slideId,
    onSelectionChange,
  }: {
    slideId: string | null;
    onSelectionChange?: (selection: AnalysisSelection) => void;
  }) => {
    useEffect(() => {
      if (slideId !== null && hoisted.selection.current) {
        onSelectionChange?.(hoisted.selection.current as AnalysisSelection);
      }
    }, [slideId, onSelectionChange]);
    return <div data-testid="analysis-mock" />;
  },
}));

vi.mock("./features/processing/ProcessingPanel", () => ({
  ProcessingPanel: () => <div data-testid="processing-mock" />,
}));

const SLIDE = { slide_id: "slide_a", display_name: "sample.tif", file_size_bytes: 10, status: "ready" };
const SLIDE_META = {
  slide_id: "slide_a",
  display_name: "sample.tif",
  width: 2048,
  height: 2048,
  level_count: 1,
  level_dimensions: [[2048, 2048]],
  level_downsamples: [1],
  mpp_x: 0.25,
  mpp_y: 0.25,
  objective_power: 40,
  vendor: "generic",
  file_size_bytes: 10,
  dzi_url: "/api/slides/slide_a/slide.dzi",
};

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

function cellsPayload() {
  const n = 40;
  return {
    schema_version: "attention-cells/1",
    layer: "attention",
    n,
    cols: 8,
    rows: 8,
    cell: Array.from({ length: 64 }, (_, i) => (i < n ? i : -1)),
    rank: Array.from({ length: n }, (_, i) => i + 1),
    value: Array.from({ length: n }, (_, i) => 0.2 - i * 0.004),
  };
}

interface Backend {
  texts?: Record<string, string> | "error";
}

/** A fetch stand-in routing the URLs the App requests onto the typed fixtures. */
function installBackend(options: Backend = {}) {
  const fetchMock = vi.fn((input: RequestInfo | URL) => {
    const url = String(input);
    if (url.endsWith("/api/slides")) return Promise.resolve(json([SLIDE]));
    if (url.endsWith("/api/slides/slide_a")) return Promise.resolve(json(SLIDE_META));
    if (url.includes("/assistant/safety-texts")) {
      if (options.texts === "error") return Promise.resolve(json({ error: { code: "down", detail: "down" } }, 500));
      const payload = safetyTextsFor("en");
      return Promise.resolve(json(options.texts ? { ...payload, texts: options.texts } : payload));
    }
    if (url.includes(`/inference/${INFERENCE_ID}/screening`)) return Promise.resolve(json(syntheticScreening()));
    if (url.includes(`/inference/${INFERENCE_ID}/attention/summary`)) return Promise.resolve(json(attentionSummaryFor()));
    if (url.includes(`/inference/${INFERENCE_ID}/attention/cells`)) return Promise.resolve(json(cellsPayload()));
    if (url.includes("/models/model_v0/card")) return Promise.resolve(json(v0CardView()));
    if (url.endsWith("/about/data")) {
      return Promise.resolve(
        json({ schema_version: "about-data/1", acknowledgement: "Acknowledgement.", gdc_citation: "Citation." }),
      );
    }
    return Promise.resolve(json({ error: { code: "not_found", detail: "not found" } }, 404));
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

function renderApp() {
  window.localStorage.setItem(LANG_STORAGE_KEY, "en");
  return render(
    <I18nProvider>
      <MemoryRouter>
        <App />
      </MemoryRouter>
    </I18nProvider>,
  );
}

async function openScreeningWithSlide() {
  fireEvent.click(await screen.findByText("sample.tif"));
  fireEvent.click(await screen.findByTestId("right-tab-screening"));
  await screen.findByTestId("screening-headline");
}

const viewer = () => hoisted.viewerProps.current as Record<string, unknown>;

beforeEach(() => {
  window.localStorage.clear();
  resetSafetyTextsCache();
  hoisted.viewerProps.current = null;
  hoisted.selection.current = selectionFor("ready");
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.localStorage.clear();
});

describe("App Screening wiring", () => {
  it("adds the Screening tab as the third right-column tab", async () => {
    installBackend();
    renderApp();
    fireEvent.click(await screen.findByText("sample.tif"));
    const tabs = screen.getAllByRole("tab").map((tab) => tab.getAttribute("data-testid"));
    expect(tabs).toEqual(["right-tab-processing", "right-tab-analysis", "right-tab-screening"]);
    expect(screen.getByTestId("right-panel-screening")).toBeInTheDocument();
  });

  it("a ready selection renders the composed tab and passes no heatmap until the switch is on", async () => {
    installBackend();
    renderApp();
    await openScreeningWithSlide();

    const texts = safetyTextsFor("en").texts;
    expect(screen.getByTestId("screening-banner")).toHaveTextContent(texts.banner);
    expect(screen.getByTestId("screening-synthetic-banner")).toBeInTheDocument();
    expect(await screen.findByTestId("heatmap-toggle")).toHaveAttribute("aria-checked", "false");
    expect(viewer().heatmap ?? null).toBeNull();
    expect(typeof viewer().heatmapTooltip).toBe("function");
  });

  it("the heatmap switch puts the decoded heatmap on the viewer with its caption, and it stays when another tab is shown", async () => {
    installBackend();
    renderApp();
    await openScreeningWithSlide();

    fireEvent.click(await screen.findByTestId("heatmap-toggle"));
    await waitFor(() => expect(viewer().heatmap).toBeTruthy());

    const heatmap = viewer().heatmap as Record<string, unknown>;
    const texts = safetyTextsFor("en");
    expect(heatmap.caption).toBe(safetyText(texts, "heatmap_caption"));
    expect(String(heatmap.caption)).toContain("association, not localisation");
    expect(heatmap.opacity).toBe(0.5);
    expect(heatmap.synthetic).toBe(true);
    expect(heatmap.syntheticLabel).toBe(safetyText(texts, "synthetic_watermark"));
    expect(heatmap.grid).toMatchObject({ cols: 8, rows: 8 });
    expect(heatmap.image).toBeInstanceOf(HTMLImageElement);
    expect((heatmap.legend as string[]).length).toBeGreaterThan(1);
    // Outlines for every top-k patch while the heatmap is drawn.
    expect((viewer().highlights as unknown[]).length).toBe(8);

    fireEvent.click(screen.getByTestId("right-tab-processing"));
    expect(viewer().heatmap).toBeTruthy();
    expect((viewer().heatmap as Record<string, unknown>).caption).toBe(heatmap.caption);
  });

  it("never passes a heatmap without the heatmap_caption safety text (T-10-02-01)", async () => {
    const texts = { ...safetyTextsFor("en").texts };
    delete (texts as Record<string, string>).heatmap_caption;
    installBackend({ texts });
    renderApp();
    await openScreeningWithSlide();

    fireEvent.click(await screen.findByTestId("heatmap-toggle"));
    // Let the PNG decode and the cells settle; the viewer must still get no heatmap.
    await waitFor(() => expect(screen.getByTestId("heatmap-toggle")).toHaveAttribute("aria-checked", "true"));
    await new Promise((resolve) => setTimeout(resolve, 50));
    expect(viewer().heatmap ?? null).toBeNull();
  });

  it("Show in viewer sends the rank-1 tile as a focus region with an incrementing nonce and outlines it", async () => {
    installBackend();
    renderApp();
    await openScreeningWithSlide();

    const tile = await screen.findByTestId("gallery-tile-1");
    const button = tile.querySelector("button") as HTMLButtonElement;
    fireEvent.click(button);
    expect(viewer().focusRegion).toEqual({ x: 1000, y: 2000, width: 256, height: 256, nonce: 1 });
    // No heatmap is drawn, so only the focused outline is passed.
    expect(viewer().highlights).toEqual([{ rank: 1, x: 1000, y: 2000, w: 256, h: 256, focused: true }]);

    fireEvent.click(button);
    expect((viewer().focusRegion as { nonce: number }).nonce).toBe(2);
  });

  it("without safety texts nothing is drawn and the banner and About data stay", async () => {
    installBackend({ texts: "error" });
    renderApp();
    fireEvent.click(await screen.findByText("sample.tif"));
    fireEvent.click(screen.getByTestId("right-tab-screening"));

    expect(await screen.findByTestId("screening-state-texts_unavailable")).toBeInTheDocument();
    expect(screen.getByTestId("screening-banner")).toBeInTheDocument();
    expect(screen.getByTestId("about-data")).toBeInTheDocument();
    expect(screen.queryByTestId("heatmap-toggle")).not.toBeInTheDocument();
    expect(viewer().heatmap ?? null).toBeNull();
  });

  it("a reported selection whose status belongs to another slide renders no output and no heatmap (CR-FE-01)", async () => {
    installBackend();
    hoisted.selection.current = { ...selectionFor("ready"), status: analysisStatus({ slide_id: "slide_b" }) };
    renderApp();
    fireEvent.click(await screen.findByText("sample.tif"));
    fireEvent.click(screen.getByTestId("right-tab-screening"));

    expect(await screen.findByTestId("screening-state-loading")).toBeInTheDocument();
    await new Promise((resolve) => setTimeout(resolve, 50));
    expect(screen.queryByTestId("screening-output")).not.toBeInTheDocument();
    expect(screen.queryByTestId("screening-headline")).not.toBeInTheDocument();
    expect(viewer().heatmap ?? null).toBeNull();
  });

  it("control: the same selection with the matching status slide renders the output", async () => {
    installBackend();
    hoisted.selection.current = { ...selectionFor("ready"), status: analysisStatus({ slide_id: "slide_a" }) };
    renderApp();
    await openScreeningWithSlide();
    expect(screen.getByTestId("screening-output")).toBeInTheDocument();
  });
});
