import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, useNavigate } from "react-router-dom";
import { App } from "./App";
import { I18nProvider, LANG_STORAGE_KEY, resetSafetyTextsCache } from "./i18n";
import type { AnalysisStatusResponse } from "./services/api";
import {
  INFERENCE_ID,
  analysisStatus,
  attentionSummaryFor,
  safetyTextsFor,
  syntheticScreening,
  v0CardView,
} from "./features/screening/fixtures";

/**
 * CR-FE-01 / XAI-04: the real AnalysisPanel is mounted (only the viewer and the processing panel are mocked), so the
 * panel -> App -> Screening tab / viewer chain is exercised across a slide switch.
 */
const hoisted = vi.hoisted(() => ({
  viewerCalls: [] as Record<string, unknown>[],
}));

vi.mock("./features/wsi-viewer/WSIViewer", () => ({
  WSIViewer: (props: Record<string, unknown>) => {
    hoisted.viewerCalls.push(props);
    return <div data-testid="viewer-mock" />;
  },
}));

vi.mock("./features/processing/ProcessingPanel", () => ({
  ProcessingPanel: () => <div data-testid="processing-mock" />,
}));

const SLIDES = [
  { slide_id: "slide_a", display_name: "sample.tif", file_size_bytes: 10, status: "ready" },
  { slide_id: "slide_b", display_name: "other.tif", file_size_bytes: 10, status: "ready" },
];

function meta(slideId: string, name: string) {
  return {
    slide_id: slideId,
    display_name: name,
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
    dzi_url: `/api/slides/${slideId}/slide.dzi`,
  };
}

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

interface Held {
  promise: Promise<AnalysisStatusResponse>;
  resolve: (status: AnalysisStatusResponse) => void;
}

function deferred(): Held {
  let resolve: (status: AnalysisStatusResponse) => void = () => {};
  const promise = new Promise<AnalysisStatusResponse>((r) => {
    resolve = r;
  });
  return { promise, resolve };
}

/** A fetch router; slide B's analysis status is held until the test resolves it. */
function installBackend() {
  const heldB = deferred();
  const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
    const url = String(input);
    if (url.endsWith("/api/slides")) return json(SLIDES);
    if (url.endsWith("/api/slides/slide_a")) return json(meta("slide_a", "sample.tif"));
    if (url.endsWith("/api/slides/slide_b")) return json(meta("slide_b", "other.tif"));
    if (url.endsWith("/api/slides/slide_a/analysis-status")) return json(analysisStatus());
    if (url.endsWith("/api/slides/slide_b/analysis-status")) return json(await heldB.promise);
    if (url.includes("/assistant/safety-texts")) return json(safetyTextsFor("en"));
    if (url.includes(`/inference/${INFERENCE_ID}/screening`)) return json(syntheticScreening());
    if (url.includes(`/inference/${INFERENCE_ID}/attention/summary`)) return json(attentionSummaryFor());
    if (url.includes(`/inference/${INFERENCE_ID}/attention/cells`)) return json(cellsPayload());
    if (url.includes("/models/model_v0/card")) return json(v0CardView());
    if (url.endsWith("/about/data")) {
      return json({ schema_version: "about-data/1", acknowledgement: "Acknowledgement.", gdc_citation: "Citation." });
    }
    return json({ error: { code: "not_found", detail: "not found" } }, 404);
  });
  vi.stubGlobal("fetch", fetchMock);
  return { fetchMock, heldB };
}

/** Direct slide-to-slide navigation, as an edited address or a Back press does it (no library page in between). */
let goTo: (path: string) => void = () => {};
function CaptureNavigate() {
  goTo = useNavigate();
  return null;
}

function renderApp() {
  window.localStorage.setItem(LANG_STORAGE_KEY, "en");
  return render(
    <I18nProvider>
      <MemoryRouter>
        <CaptureNavigate />
        <App />
      </MemoryRouter>
    </I18nProvider>,
  );
}

const SELECTORS = '[data-testid="screening-output"], [data-testid="screening-headline"]';

function containsScreeningOutput(node: Node): boolean {
  if (!(node instanceof Element)) return false;
  return node.matches(SELECTORS) || node.querySelector(SELECTORS) !== null;
}

/** Slide A ready, Screening tab open, heatmap switched on and on the viewer. */
async function readyWithHeatmapOnA() {
  fireEvent.click(await screen.findByText("sample.tif"));
  fireEvent.click(screen.getByTestId("right-tab-screening"));
  await screen.findByTestId("screening-headline");
  fireEvent.click(await screen.findByTestId("heatmap-toggle"));
  await waitFor(() => expect(hoisted.viewerCalls[hoisted.viewerCalls.length - 1].heatmap).toBeTruthy());
}

beforeEach(() => {
  window.localStorage.clear();
  resetSafetyTextsCache();
  hoisted.viewerCalls.length = 0;
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.localStorage.clear();
});

describe("App slide switch with the real AnalysisPanel", () => {
  it("slide A's output never renders for slide B", async () => {
    const { heldB } = installBackend();
    renderApp();
    await readyWithHeatmapOnA();

    const offending: string[] = [];
    const observer = new MutationObserver((records) => {
      for (const record of records) {
        record.addedNodes.forEach((node) => {
          if (containsScreeningOutput(node)) offending.push("added screening output");
        });
      }
    });
    observer.observe(document.body, { childList: true, subtree: true });
    const before = hoisted.viewerCalls.length;

    act(() => goTo("/slides/slide_b/results"));
    await screen.findByTestId("screening-state-loading");

    const afterSwitch = hoisted.viewerCalls.slice(before);
    expect(afterSwitch.length).toBeGreaterThan(0);
    for (const props of afterSwitch) {
      expect(props.heatmap ?? null).toBeNull();
      expect((props.highlights as unknown[]) ?? []).toEqual([]);
    }
    expect(screen.queryByTestId("screening-output")).not.toBeInTheDocument();
    expect(screen.queryByTestId("screening-headline")).not.toBeInTheDocument();

    // B's own status arrives with no inference result: A's prediction still does not appear.
    heldB.resolve(analysisStatus({ slide_id: "slide_b", inference_results: [] }));
    await waitFor(() => expect(screen.queryByTestId("screening-state-loading")).not.toBeInTheDocument());
    await new Promise((resolve) => setTimeout(resolve, 30));
    observer.disconnect();

    expect(offending).toEqual([]);
    expect(screen.queryByTestId("screening-headline")).not.toBeInTheDocument();
    for (const props of hoisted.viewerCalls.slice(before)) {
      expect(props.heatmap ?? null).toBeNull();
      expect((props.highlights as unknown[]) ?? []).toEqual([]);
    }
  });

  it("the library page shows no screening output and mounts no viewer", async () => {
    installBackend();
    renderApp();
    expect(await screen.findByText("sample.tif")).toBeInTheDocument();
    expect(screen.queryByTestId("screening-tab")).not.toBeInTheDocument();
    expect(screen.queryByTestId("screening-headline")).not.toBeInTheDocument();
    expect(hoisted.viewerCalls).toEqual([]);
  });
});
