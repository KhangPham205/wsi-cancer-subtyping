import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { en, I18nProvider, LANG_STORAGE_KEY, safetyText } from "../../i18n";
import type { Lang } from "../../i18n";
import { overviewUrl } from "../../services/api";
import type { HeatmapParams, SafetyTextsPayload } from "../../services/api";
import { INFERENCE_ID, safetyTextsFor } from "./fixtures";
import { OverviewThumbs } from "./OverviewThumbs";

interface RenderOptions {
  lang?: Lang;
  heatmapAvailable?: boolean;
  params?: HeatmapParams;
  inferenceId?: string;
  texts?: SafetyTextsPayload | null;
}

function thumbsElement(options: RenderOptions = {}) {
  return (
    <I18nProvider>
      <OverviewThumbs
        inferenceId={options.inferenceId ?? INFERENCE_ID}
        heatmapAvailable={options.heatmapAvailable ?? true}
        params={options.params ?? {}}
        texts={options.texts === undefined ? safetyTextsFor(options.lang ?? "en") : options.texts}
      />
    </I18nProvider>
  );
}

function renderThumbs(options: RenderOptions = {}) {
  window.localStorage.setItem(LANG_STORAGE_KEY, options.lang ?? "en");
  return render(thumbsElement(options));
}

beforeEach(() => {
  window.localStorage.clear();
});

afterEach(() => {
  cleanup();
  window.localStorage.clear();
});

describe("OverviewThumbs", () => {
  it("puts the association caption directly under the heatmap image", () => {
    renderThumbs();
    const caption = screen.getByTestId("overview-heatmap-caption");
    expect(caption.textContent).toBe(safetyText(safetyTextsFor("en"), "heatmap_caption"));
    expect(caption.textContent).toContain("association, not localisation");
    const image = screen.getByTestId("overview-heatmap").querySelector("img") as HTMLImageElement;
    expect(image).not.toBeNull();
    // The image box is the caption's previous sibling: nothing sits between the picture and its caption.
    expect(caption.previousElementSibling).toBe(image.parentElement);
    expect(caption.previousElementSibling?.contains(image)).toBe(true);
    expect(screen.getByTestId("overview-original").querySelector("[data-testid='overview-heatmap-caption']")).toBeNull();
  });

  it("requests both variants at max_size 512, the heatmap with the current heatmap parameters", () => {
    const params: HeatmapParams = { layer: "attention", norm: "linear", topPct: 20 };
    renderThumbs({ params });
    const original = screen.getByTestId("overview-original").querySelector("img") as HTMLImageElement;
    const heatmap = screen.getByTestId("overview-heatmap").querySelector("img") as HTMLImageElement;
    expect(original.getAttribute("src")).toBe(overviewUrl(INFERENCE_ID, { variant: "original", maxSize: 512 }));
    expect(heatmap.getAttribute("src")).toBe(overviewUrl(INFERENCE_ID, { variant: "heatmap", maxSize: 512, ...params }));
    expect(original.getAttribute("src")).toContain("max_size=512");
    expect(heatmap.getAttribute("src")).toContain("norm=linear");
    expect(heatmap.getAttribute("src")).toContain("top_pct=20");
    expect(original).toHaveAttribute("alt", en["overview.alt.original"]);
    expect(heatmap).toHaveAttribute("alt", en["overview.alt.heatmap"]);
    expect(original).toHaveAttribute("loading", "lazy");
    expect(heatmap).toHaveAttribute("loading", "lazy");
  });

  it("sends the fixed rank scale for a contribution layer, as the heatmap overlay does", () => {
    renderThumbs({ params: { layer: "contribution:LUAD", norm: "linear", topPct: 100 } });
    const heatmap = screen.getByTestId("overview-heatmap").querySelector("img") as HTMLImageElement;
    expect(heatmap.getAttribute("src")).toBe(
      overviewUrl(INFERENCE_ID, { variant: "heatmap", maxSize: 512, layer: "contribution:LUAD", norm: "rank", topPct: 100 }),
    );
  });

  it("labels the two thumbnails side by side", () => {
    renderThumbs();
    expect(within(screen.getByTestId("overview-original")).getByText(en["overview.original"])).toBeInTheDocument();
    expect(within(screen.getByTestId("overview-heatmap")).getByText(en["overview.heatmap"])).toBeInTheDocument();
  });

  it("shows the unavailable box in the heatmap slot while the original stays", () => {
    renderThumbs({ heatmapAvailable: false });
    const slot = screen.getByTestId("overview-heatmap");
    expect(slot.querySelector("img")).toBeNull();
    expect(slot.querySelector(".analysis-unavailable")).toHaveTextContent(en["overview.unavailable"]);
    expect(screen.queryByTestId("overview-heatmap-caption")).not.toBeInTheDocument();
    expect(screen.getByTestId("overview-original").querySelector("img")).not.toBeNull();
  });

  it("swaps only the image that failed to load", () => {
    renderThumbs();
    const heatmap = screen.getByTestId("overview-heatmap").querySelector("img") as HTMLImageElement;
    fireEvent.error(heatmap);
    expect(screen.getByTestId("overview-heatmap").querySelector("img")).toBeNull();
    expect(screen.getByTestId("overview-heatmap").querySelector(".analysis-unavailable")).toHaveTextContent(
      en["overview.unavailable"],
    );
    expect(screen.getByTestId("overview-original").querySelector("img")).not.toBeNull();

    cleanup();
    renderThumbs();
    fireEvent.error(screen.getByTestId("overview-original").querySelector("img") as HTMLImageElement);
    expect(screen.getByTestId("overview-original").querySelector("img")).toBeNull();
    expect(screen.getByTestId("overview-heatmap").querySelector("img")).not.toBeNull();
    expect(screen.getByTestId("overview-heatmap-caption")).toBeInTheDocument();
  });

  it("tries the heatmap again when its parameters change after a failure", () => {
    const { rerender } = renderThumbs();
    fireEvent.error(screen.getByTestId("overview-heatmap").querySelector("img") as HTMLImageElement);
    expect(screen.getByTestId("overview-heatmap").querySelector("img")).toBeNull();
    rerender(thumbsElement({ params: { topPct: 10 } }));
    expect(screen.getByTestId("overview-heatmap").querySelector("img")).not.toBeNull();
  });

  it("reserves the aspect ratio of the first loaded image so the boxes do not jump", () => {
    renderThumbs();
    const box = () => screen.getByTestId("overview-original").querySelector("img")?.parentElement as HTMLElement;
    expect(box().style.aspectRatio).not.toBe("");
    const image = screen.getByTestId("overview-original").querySelector("img") as HTMLImageElement;
    Object.defineProperty(image, "naturalWidth", { value: 512, configurable: true });
    Object.defineProperty(image, "naturalHeight", { value: 256, configurable: true });
    fireEvent.load(image);
    expect(box().style.aspectRatio).toBe("512 / 256");
    const heatmapBox = screen.getByTestId("overview-heatmap").querySelector("img")?.parentElement as HTMLElement;
    expect(heatmapBox.style.aspectRatio).toBe("512 / 256");
  });

  it("shows the unavailable box instead of throwing when the inference id is not valid", () => {
    renderThumbs({ inferenceId: "../../etc/passwd" });
    expect(screen.getByTestId("overview-original").querySelector("img")).toBeNull();
    expect(screen.getByTestId("overview-heatmap").querySelector("img")).toBeNull();
    expect(screen.getAllByText(en["overview.unavailable"])).toHaveLength(2);
  });

  it("renders no heatmap image without the heatmap_caption safety text (WR-FS-01, R-19)", () => {
    const full = safetyTextsFor("en");
    const texts = { ...full, texts: { ...full.texts } } as SafetyTextsPayload;
    delete (texts.texts as Record<string, string>).heatmap_caption;
    for (const missing of [texts, null]) {
      cleanup();
      renderThumbs({ texts: missing });
      const slot = screen.getByTestId("overview-heatmap");
      expect(slot.querySelector("img")).toBeNull();
      expect(slot.querySelector(".analysis-unavailable")).toHaveTextContent(en["screening.texts_unavailable"]);
      expect(screen.queryByTestId("overview-heatmap-caption")).not.toBeInTheDocument();
      expect(screen.getByTestId("overview-original").querySelector("img")).not.toBeNull();
    }
  });

  it("an empty heatmap_caption counts as missing", () => {
    const full = safetyTextsFor("en");
    renderThumbs({ texts: { ...full, texts: { ...full.texts, heatmap_caption: "" } } as SafetyTextsPayload });
    expect(screen.getByTestId("overview-heatmap").querySelector("img")).toBeNull();
  });
});
