import "@testing-library/jest-dom/vitest";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { StatusBar } from "../components/StatusBar";
import { App } from "../App";
import { I18nProvider, LANG_STORAGE_KEY, resetSafetyTextsCache } from "./index";

/** The viewer reports a zoom level through onZoom; the (mocked) viewer lets a test do that. */
const hoisted = vi.hoisted(() => ({ onZoom: { current: null as ((zoom: number) => void) | null } }));

vi.mock("../features/wsi-viewer/WSIViewer", () => ({
  WSIViewer: ({ onZoom }: { onZoom?: (zoom: number) => void }) => {
    hoisted.onZoom.current = onZoom ?? null;
    return <div data-testid="viewer-mock" />;
  },
}));
vi.mock("../features/analysis/AnalysisPanel", () => ({ AnalysisPanel: () => <div data-testid="analysis-mock" /> }));
vi.mock("../features/processing/ProcessingPanel", () => ({ ProcessingPanel: () => <div data-testid="processing-mock" /> }));

const SLIDE = { slide_id: "slide_a", display_name: "sample.tif", file_size_bytes: 1536, status: "ready" };
const SLIDE_META = {
  slide_id: "slide_a",
  display_name: "sample.tif",
  width: 46000,
  height: 32000,
  level_count: 2,
  level_dimensions: [
    [46000, 32000],
    [11500, 8000],
  ],
  level_downsamples: [1, 4],
  mpp_x: 0.25,
  mpp_y: 0.2512,
  objective_power: 40,
  vendor: "generic",
  file_size_bytes: 1536,
  dzi_url: "/api/slides/slide_a/slide.dzi",
};

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

function installBackend(slides: unknown[] = [SLIDE]) {
  vi.stubGlobal(
    "fetch",
    vi.fn((input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith("/api/slides")) return Promise.resolve(json(slides));
      if (url.endsWith("/api/slides/slide_a")) return Promise.resolve(json(SLIDE_META));
      return Promise.resolve(json({ error: { code: "not_found", detail: "not found" } }, 404));
    }),
  );
}

function renderApp(lang: "en" | "vi") {
  window.localStorage.setItem(LANG_STORAGE_KEY, lang);
  return render(
    <I18nProvider>
      <App />
    </I18nProvider>,
  );
}

beforeEach(() => {
  window.localStorage.clear();
  resetSafetyTextsCache();
  hoisted.onZoom.current = null;
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.localStorage.clear();
  document.documentElement.lang = "";
});

const SLIDES = [SLIDE] as never;

describe("existing chrome: header and status bar", () => {
  it("EN header and status bar keep the literal strings", () => {
    installBackend();
    renderApp("en");
    const header = document.querySelector("header.app__header") as HTMLElement;
    expect(within(header).getByRole("heading", { level: 1 })).toHaveTextContent(/^WSI Viewer$/);
    expect(header.querySelector(".app__subtitle")?.textContent).toBe("Phase 3 · Tissue, Patches & AI Analysis");
    expect(screen.getByTestId("status-bar")).toHaveTextContent("No slide selected");
  });

  it("StatusBar renders the EN literals for the slide and the zoom", () => {
    render(
      <I18nProvider>
        <StatusBar selectedId="slide_a" slides={SLIDES} viewerError={null} zoom={1.5} />
      </I18nProvider>,
    );
    expect(screen.getByTestId("status-bar").textContent).toBe("Slide: sample.tifZoom: 1.50×");
  });

  it("VI toggle changes existing chrome (header and status bar)", () => {
    installBackend();
    renderApp("en");
    fireEvent.click(screen.getByTestId("lang-toggle-vi"));
    const header = document.querySelector("header.app__header") as HTMLElement;
    expect(within(header).getByRole("heading", { level: 1 }).textContent).not.toBe("WSI Viewer");
    expect(header.querySelector(".app__subtitle")?.textContent).not.toBe("Phase 3 · Tissue, Patches & AI Analysis");
    expect(screen.getByTestId("status-bar")).not.toHaveTextContent("No slide selected");
    expect(screen.getByTestId("status-bar")).toHaveTextContent("Chưa chọn slide");
  });

  it("VI StatusBar renders the drafts with a locale-aware zoom", () => {
    window.localStorage.setItem(LANG_STORAGE_KEY, "vi");
    render(
      <I18nProvider>
        <StatusBar selectedId="slide_a" slides={SLIDES} viewerError={null} zoom={1.5} />
      </I18nProvider>,
    );
    const text = screen.getByTestId("status-bar").textContent ?? "";
    expect(text).toContain("sample.tif");
    expect(text).toContain("1,50×");
    expect(text).not.toContain("Zoom:");
    expect(text).not.toContain("Slide:");
  });
});
