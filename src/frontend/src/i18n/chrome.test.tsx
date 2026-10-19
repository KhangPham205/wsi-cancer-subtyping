import "@testing-library/jest-dom/vitest";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import indexHtml from "../../index.html?raw";
import { StatusBar } from "../components/StatusBar";
import { App } from "../App";
import { MetadataPanel } from "../features/slide-metadata/MetadataPanel";
import { SlideBrowser, formatBytes } from "../features/slide-browser/SlideBrowser";
import type { SlideMetadata } from "../services/api";
import { allowedDataTerms, findForbidden } from "../test/safetyTerms";
import type { AnalysisStatusResponse, InferenceResult } from "../services/api";
import { I18nProvider, LANG_STORAGE_KEY, en, resetSafetyTextsCache, vi as viMessages } from "./index";

/** The viewer reports a zoom level through onZoom; the (mocked) viewer lets a test do that. */
const hoisted = vi.hoisted(() => ({ onZoom: { current: null as ((zoom: number) => void) | null } }));

vi.mock("../features/wsi-viewer/WSIViewer", () => ({
  WSIViewer: ({ onZoom }: { onZoom?: (zoom: number) => void }) => {
    hoisted.onZoom.current = onZoom ?? null;
    return <div data-testid="viewer-mock" />;
  },
}));
vi.mock("../features/analysis/AnalysisPanel", () => ({ AnalysisPanel: () => <div data-testid="analysis-mock" /> }));
// The panel mocks above keep the App tests light; the migrated-chrome tests below render the real components.
const { AnalysisPanel: RealAnalysisPanel } = await vi.importActual<typeof import("../features/analysis/AnalysisPanel")>(
  "../features/analysis/AnalysisPanel",
);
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
const META = SLIDE_META as unknown as SlideMetadata;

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

const BROWSER_PROPS = { loading: false, error: null, selectedId: null, onSelect: vi.fn(), onRefresh: vi.fn() };

function inLang(lang: "en" | "vi", node: React.ReactElement) {
  window.localStorage.setItem(LANG_STORAGE_KEY, lang);
  return render(<I18nProvider>{node}</I18nProvider>);
}

describe("existing chrome: slide browser and metadata", () => {
  it("EN slide browser keeps the literal strings", () => {
    const { unmount } = inLang("en", <SlideBrowser {...BROWSER_PROPS} slides={[]} />);
    expect(screen.getByRole("heading", { level: 2 })).toHaveTextContent(/^Slides$/);
    const refresh = screen.getByRole("button", { name: "Refresh" });
    expect(refresh).toHaveAttribute("title", "Refresh slide list");
    const empty = screen.getByTestId("slides-empty");
    expect(empty.textContent).toBe("No slides found. Place .svs files in data/raw/ and restart the backend.");
    expect(empty.querySelector("code")?.textContent).toBe("data/raw/");
    unmount();
    inLang("en", <SlideBrowser {...BROWSER_PROPS} loading slides={[]} />);
    expect(screen.getByTestId("slides-loading")).toHaveTextContent("Loading slides…");
  });

  it("slide browser and metadata follow the language", () => {
    const { unmount } = inLang("vi", <SlideBrowser {...BROWSER_PROPS} slides={[]} />);
    expect(screen.getByRole("heading", { level: 2 }).textContent).not.toBe("Slides");
    expect(screen.getByTestId("slides-empty").textContent).not.toContain("No slides found");
    expect(screen.getByTestId("slides-empty").querySelector("code")?.textContent).toBe("data/raw/");
    expect(screen.queryByRole("button", { name: "Refresh" })).toBeNull();
    unmount();
    inLang("vi", <SlideBrowser {...BROWSER_PROPS} loading slides={[]} />);
    expect(screen.getByTestId("slides-loading").textContent).not.toContain("Loading slides");
  });

  it("slide list items format the size in the UI language", () => {
    const slides = [{ slide_id: "s", display_name: "alpha", file_size_bytes: 1536, status: "ready" }] as never;
    const { unmount } = inLang("en", <SlideBrowser {...BROWSER_PROPS} slides={slides} />);
    expect(screen.getByText("1.5 KB · ready")).toBeInTheDocument();
    unmount();
    inLang("vi", <SlideBrowser {...BROWSER_PROPS} slides={slides} />);
    expect(screen.getByText("1,5 KB · ready")).toBeInTheDocument();
  });

  it("formatBytes keeps the old EN output, including values that would group", () => {
    expect(formatBytes(10)).toBe("10 B");
    expect(formatBytes(1536)).toBe("1.5 KB");
    expect(formatBytes(1024 * 1024 - 1)).toBe("1024.0 KB");
    expect(formatBytes(5 * 1024 * 1024)).toBe("5.0 MB");
    expect(formatBytes(3 * 1024 * 1024 * 1024)).toBe("3.00 GB");
    expect(formatBytes(1536, "vi")).toBe("1,5 KB");
  });

  it("metadata panel EN keeps the labels and renders numbers as before", () => {
    inLang("en", <MetadataPanel metadata={META} loading={false} error={null} />);
    const panel = screen.getByTestId("metadata-panel");
    expect(within(panel).getByRole("heading", { level: 2 })).toHaveTextContent(/^Metadata$/);
    for (const label of ["Slide", "Width", "Height", "Native levels", "MPP X", "MPP Y", "Objective power", "Vendor", "File size"]) {
      expect(within(panel).getByText(label, { selector: "dt" })).toBeInTheDocument();
    }
    expect(within(panel).getByText("46,000 px")).toBeInTheDocument();
    expect(within(panel).getByText("32,000 px")).toBeInTheDocument();
    expect(within(panel).getByText("0.2500")).toBeInTheDocument();
    expect(within(panel).getByText("0.2512")).toBeInTheDocument();
    expect(within(panel).getByText("40.0")).toBeInTheDocument();
    expect(within(panel).getByText("Pyramid levels (2)")).toBeInTheDocument();
    expect(within(panel).getByText("4.00×")).toBeInTheDocument();
    expect(within(panel).getByText("Dimensions")).toBeInTheDocument();
    expect(within(panel).getByText("Downsample")).toBeInTheDocument();
  });

  it("metadata panel VI renders drafts and a width of 46000 as 46.000", () => {
    inLang("vi", <MetadataPanel metadata={META} loading={false} error={null} />);
    const panel = screen.getByTestId("metadata-panel");
    expect(within(panel).getByText(/^46\.000 /)).toBeInTheDocument();
    expect(within(panel).queryByText("46,000 px")).toBeNull();
    expect(within(panel).getByText("0,2512")).toBeInTheDocument();
    expect(within(panel).getByText("40,0")).toBeInTheDocument();
    expect(within(panel).getByText("4,00×")).toBeInTheDocument();
    expect(within(panel).queryByText("Width", { selector: "dt" })).toBeNull();
    expect(within(panel).queryByText("Pyramid levels (2)")).toBeNull();
    expect(within(panel).getByRole("heading", { level: 2 }).textContent).not.toBe("Metadata");
  });

  it("metadata panel states follow the language", () => {
    const { unmount } = inLang("en", <MetadataPanel metadata={null} loading={false} error={null} />);
    expect(screen.getByText("Select a slide to inspect.")).toBeInTheDocument();
    unmount();
    const second = inLang("en", <MetadataPanel metadata={null} loading error={null} />);
    expect(screen.getByText("Loading metadata…")).toBeInTheDocument();
    second.unmount();
    inLang("vi", <MetadataPanel metadata={null} loading={false} error={null} />);
    expect(screen.queryByText("Select a slide to inspect.")).toBeNull();
  });

  it("the page title is neutral and the static lang stays en", () => {
    expect(indexHtml).toContain("<title>WSI Viewer — Cancer Subtyping</title>");
    expect(indexHtml).not.toMatch(/Phase \d/);
    expect(indexHtml).toContain('<html lang="en">');
  });
});

const ANALYSIS_ENCODER = {
  encoder_id: "resnet50_trunc_imagenet", encoder_version: "1.0.0", display_name: "ResNet-50", category: "baseline",
  pretraining_domain: "natural_images", embedding_dim: 1024, license: "BSD-3-Clause", source: "torchvision",
  available: true, unavailable_reason: null,
};
const ANALYSIS_EXTRACTION = {
  extraction_id: "ext_0123456789abcdef", status: "ready" as const, patch_count: 40,
  extraction_config: { output_width: 256, output_height: 256, resolution_mode: "native_level" },
  native_level: 0, native_level_downsample: 1,
};
const CALIBRATED_RESULT = {
  inference_id: "inf_1", status: "completed", slide_id: "slide_a", slide_version: "1:1:1",
  extraction_id: ANALYSIS_EXTRACTION.extraction_id, task_id: "task_x", task_name: "Task X",
  model_id: "model_x", model_version: "1.0.0", model_architecture: "abmil", model_provenance: "trained_on_labeled_data",
  encoder_id: ANALYSIS_ENCODER.encoder_id, encoder_version: "1.0.0", encoder_category: "baseline",
  feature_cache_id: "feat_1", feature_cache_hit: true, class_names: ["alpha", "beta"], predicted_class: "alpha",
  predicted_index: 0, class_probabilities: { alpha: 0.7, beta: 0.3 }, class_probabilities_display: { alpha: "70.0%", beta: "30.0%" },
  calibrated_class_probabilities: { alpha: 0.874, beta: 0.126 },
  calibrated_class_probabilities_display: { alpha: "87.4%", beta: "12.6%" },
  calibration: { method: "temperature_scaling", temperature: 1.8, source: "cv_oof" },
  patch_count: 40, attention_available: true, device: { device: "cpu", name: "CPU" }, runtime: { total_seconds: 1.5 },
  pipeline_version: "1.0.0", disclaimer: "Research software output.", created_at: "2026-01-01T00:00:00Z",
} as unknown as InferenceResult;
const ANALYSIS_STATUS = {
  slide_id: "slide_a", patch_extractions: [ANALYSIS_EXTRACTION],
  feature_caches: [{ feature_id: "feat_1", extraction_id: ANALYSIS_EXTRACTION.extraction_id, patch_count: 40, embedding_dim: 1024,
                     encoder_id: ANALYSIS_ENCODER.encoder_id, encoder_version: "1.0.0" }],
  encoders: [ANALYSIS_ENCODER],
  models: [{ model_id: "model_x", status: "available", class_names: ["alpha", "beta"], task_name: "Task X",
             provenance: "trained_on_labeled_data" }],
  active_jobs: [], recent_jobs: [], inference_results: [CALIBRATED_RESULT],
  model_unavailable_message: "Model unavailable — training/checkpoint required.",
} as unknown as AnalysisStatusResponse;

function installAnalysisBackend() {
  vi.stubGlobal(
    "fetch",
    vi.fn(() => Promise.resolve(json(ANALYSIS_STATUS))),
  );
}

describe("existing chrome: AI Analysis panel", () => {
  it("analysis panel confidence in VI", async () => {
    installAnalysisBackend();
    const { unmount } = inLang("en", <RealAnalysisPanel slideId="slide_a" />);
    const enPanel = await screen.findByTestId("analysis-prediction");
    expect(screen.getByRole("heading", { level: 2 })).toHaveTextContent(/^AI Analysis$/);
    expect(screen.getByTestId("analysis-confidence-heading")).toHaveTextContent("Model confidence (not severity) temperature-calibrated");
    expect(within(enPanel).getByText("87.4%")).toBeInTheDocument();
    expect(within(enPanel).getByText("12.6%")).toBeInTheDocument();
    unmount();
    cleanup();

    installAnalysisBackend();
    inLang("vi", <RealAnalysisPanel slideId="slide_a" />);
    const viPanel = await screen.findByTestId("analysis-prediction");
    expect(within(viPanel).getByText("87,4%")).toBeInTheDocument();
    expect(within(viPanel).getByText("12,6%")).toBeInTheDocument();
    expect(within(viPanel).queryByText("87.4%")).toBeNull();
    expect(screen.getByRole("heading", { level: 2 }).textContent).toBe(viMessages["analysis.title"]);
    expect(screen.getByTestId("analysis-confidence-heading").textContent).toContain(viMessages["analysis.result.confidence_heading"]);
    expect(screen.getByTestId("analysis-confidence-heading").textContent).not.toContain("Model confidence");
    expect(screen.getByTestId("analysis-patch-ready").textContent).not.toContain("Patch data ready");
    expect(screen.getByTestId("analysis-features-ready").textContent).not.toContain("Features ready");
    expect(screen.getByTestId("analysis-predict").textContent).toBe(viMessages["analysis.predict.rerun"]);
    expect(screen.getByTestId("analysis-pipeline-version").textContent).toBe("Quy trình 1.0.0");
  });

  it("analysis panel shows n/a for a value the shared formatter rejects", async () => {
    const broken = {
      ...CALIBRATED_RESULT,
      calibrated_class_probabilities: { alpha: 1.5, beta: 0.126 },
      calibrated_class_probabilities_display: { alpha: "150.0%", beta: "12.6%" },
    } as unknown as InferenceResult;
    vi.stubGlobal("fetch", vi.fn(() => Promise.resolve(json({ ...ANALYSIS_STATUS, inference_results: [broken] }))));
    inLang("vi", <RealAnalysisPanel slideId="slide_a" />);
    const panel = await screen.findByTestId("analysis-prediction");
    expect(within(panel).getByText("12,6%")).toBeInTheDocument();
    expect(within(panel).queryByText("150.0%")).toBeNull();
    expect(within(panel).getAllByText(viMessages["analysis.na"]).length).toBeGreaterThan(0);
  });
});

describe("catalogue still clean with the chrome keys", () => {
  const chromeKeys = Object.keys(en).filter((key) => /^(app|status|slides|metadata|analysis)\./.test(key));

  it("every chrome key exists in both languages with non-empty values", () => {
    expect(chromeKeys.length).toBeGreaterThanOrEqual(25);
    for (const key of chromeKeys) {
      expect((viMessages as Record<string, string>)[key], key).toBeTruthy();
    }
  });

  it("no forbidden term in the chrome keys after negations", () => {
    expect(allowedDataTerms("en").length).toBeGreaterThan(0);
    const offenders: string[] = [];
    for (const key of chromeKeys) {
      const enHits = findForbidden((en as Record<string, string>)[key], "en");
      const viHits = findForbidden((viMessages as Record<string, string>)[key], "vi");
      if (enHits.length > 0 || viHits.length > 0) offenders.push(key);
    }
    expect(offenders).toEqual([]);
  });
});
