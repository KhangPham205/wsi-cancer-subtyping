import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, useLocation, useNavigate } from "react-router-dom";
import { App } from "./App";
import { I18nProvider, resetSafetyTextsCache } from "./i18n";
import { analysisStatus, safetyTextsFor } from "./features/screening/fixtures";
import type { ModelInfo } from "./services/api";

/** Phase 22 step 1: slide, view and model live in the URL. The real AnalysisPanel is mounted; the viewer counts its mounts. */
const hoisted = vi.hoisted(() => ({ viewerMounts: 0 }));

vi.mock("./features/wsi-viewer/WSIViewer", async () => {
  const { useEffect } = await import("react");
  return {
    WSIViewer: () => {
      useEffect(() => {
        hoisted.viewerMounts += 1;
      }, []);
      return <div data-testid="viewer-mock" />;
    },
  };
});
vi.mock("./features/processing/ProcessingPanel", () => ({ ProcessingPanel: () => <div data-testid="processing-mock" /> }));

const SLIDE = { slide_id: "slide_a", display_name: "sample.tif", file_size_bytes: 10, status: "ready" };
const META = {
  ...SLIDE, width: 2048, height: 2048, level_count: 1, level_dimensions: [[2048, 2048]], level_downsamples: [1],
  mpp_x: 0.25, mpp_y: 0.25, objective_power: 40, vendor: "generic", dzi_url: "/api/slides/slide_a/slide.dzi",
};

const base = analysisStatus();
const [first] = base.models;
const second: ModelInfo = { ...first, model_id: "model_other", deployed: false };
const STATUS = analysisStatus({ models: [{ ...first, deployed: true }, second] });

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

function installBackend(slideResponse: () => Response = () => json(META)) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith("/api/slides")) return json([SLIDE, { ...SLIDE, slide_id: "slide_x", display_name: "broken.svs", status: "error" }]);
      if (url.endsWith("/analysis-status")) return json(STATUS);
      if (/\/api\/slides\/[^/]+$/.test(url)) return slideResponse();
      if (url.includes("/assistant/safety-texts")) return json(safetyTextsFor("en"));
      return json({ error: { code: "not_found", detail: "not found" } }, 404);
    }),
  );
}

let address = "";
let navigate: ReturnType<typeof useNavigate>;
function Probe() {
  const location = useLocation();
  address = location.pathname + location.search;
  navigate = useNavigate();
  return null;
}

function open(path: string) {
  return render(
    <I18nProvider>
      <MemoryRouter initialEntries={[path]}>
        <Probe />
        <App />
      </MemoryRouter>
    </I18nProvider>,
  );
}

const selected = (id: string) => expect(screen.getByTestId(`right-tab-${id}`)).toHaveAttribute("aria-selected", "true");
const modelSelect = () => screen.findByTestId<HTMLSelectElement>("analysis-model-select");

beforeEach(() => {
  window.localStorage.clear();
  resetSafetyTextsCache();
  hoisted.viewerMounts = 0;
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("URL routing", () => {
  it("a library entry is a real link and opens the slide; an unreadable slide is not a link", async () => {
    installBackend();
    open("/");
    const link = await screen.findByRole("link", { name: /sample\.tif/ });
    expect(link).toHaveAttribute("href", "/slides/slide_a");
    expect(screen.queryByRole("link", { name: /broken\.svs/ })).toBeNull();
    fireEvent.click(link);
    const heading = await screen.findByRole("heading", { level: 1, name: "sample.tif" });
    expect(address).toBe("/slides/slide_a");
    expect(heading).toHaveFocus();
    await waitFor(() => expect(document.title).toBe("sample.tif — Lung slide review"));
  });

  it("a pasted link restores the view and the model", async () => {
    installBackend();
    open("/slides/slide_a/analysis?model=model_other");
    selected("analysis");
    expect((await modelSelect()).value).toBe("model_other");
    expect(screen.queryByTestId("linked-model-missing")).toBeNull();
  });

  it("choosing a model and changing view update the URL, Back undoes them, and the viewer is never remounted", async () => {
    installBackend();
    open("/slides/slide_a/analysis");
    expect((await modelSelect()).value).toBe(first.model_id);

    fireEvent.change(await modelSelect(), { target: { value: "model_other" } });
    expect(address).toBe("/slides/slide_a/analysis?model=model_other");
    fireEvent.click(screen.getByTestId("right-tab-screening"));
    expect(address).toBe("/slides/slide_a/results?model=model_other");
    selected("screening");

    act(() => navigate(-1));
    selected("analysis");
    act(() => navigate(-1));
    expect(address).toBe("/slides/slide_a/analysis");
    expect((await modelSelect()).value).toBe(first.model_id);
    expect(hoisted.viewerMounts).toBe(1);
  });

  it("each results section has its own address, and Back returns to the previous section", async () => {
    installBackend();
    open("/slides/slide_a/results/report?model=model_other");
    selected("screening");
    expect(screen.getByTestId("results-tab-report")).toHaveAttribute("aria-selected", "true");
    fireEvent.click(screen.getByTestId("results-tab-model"));
    expect(address).toBe("/slides/slide_a/results/model?model=model_other");
    fireEvent.click(screen.getByTestId("results-tab-summary"));
    expect(address).toBe("/slides/slide_a/results?model=model_other");
    act(() => navigate(-2));
    expect(screen.getByTestId("results-tab-report")).toHaveAttribute("aria-selected", "true");
    expect(hoisted.viewerMounts).toBe(1);
  });

  it("a slide the models were trained on carries its tag beside the name", async () => {
    installBackend(() => json({ ...META, cohort_partition: "development" }));
    open("/slides/slide_a/results");
    expect(await screen.findByTestId("slide-dev-cohort")).toHaveTextContent("seen in training");
  });

  it("a link naming an unavailable model says so instead of silently showing another model", async () => {
    installBackend();
    open("/slides/slide_a/results?model=gone");
    expect(await screen.findByTestId("linked-model-missing")).toHaveTextContent("gone");
  });

  it("an unknown slide, view or address shows its not-found page with a way back", async () => {
    installBackend(() => json({ error: { code: "slide_not_found", detail: "Unknown slide" } }, 404));
    const { unmount } = open("/slides/slide_zzz");
    expect(await screen.findByTestId("not-found-slide")).toBeInTheDocument();
    expect(screen.queryByTestId("viewer-mock")).toBeNull();
    fireEvent.click(screen.getByRole("link", { name: "Go to all slides" }));
    expect(await screen.findByTestId("library-page")).toBeInTheDocument();
    unmount();
    for (const path of ["/slides/slide_a/nonsense", "/slides/slide_a/results/nonsense", "/slides/slide_a/results/summary", "/slides/slide_a/analysis/heatmap", "/nowhere"]) {
      const view = open(path);
      expect(screen.getByTestId("not-found-page")).toBeInTheDocument();
      view.unmount();
    }
  });

  it("a server failure is not reported as a missing slide", async () => {
    installBackend(() => json({ error: { code: "internal", detail: "Server trouble" } }, 500));
    open("/slides/slide_a");
    expect(await screen.findByText("Server trouble")).toBeInTheDocument();
    expect(screen.queryByTestId("not-found-slide")).toBeNull();
  });
});

describe("theme", () => {
  it("is light by default; the switch applies and stores dark", async () => {
    installBackend();
    open("/");
    fireEvent.click(screen.getByRole("button", { name: "Dark theme" }));
    expect(document.documentElement.dataset.theme).toBe("dark");
    expect(window.localStorage.getItem("wsi.theme")).toBe("dark");
    fireEvent.click(screen.getByRole("button", { name: "Light theme" }));
    expect(document.documentElement.dataset.theme).toBe("light");
  });
});
