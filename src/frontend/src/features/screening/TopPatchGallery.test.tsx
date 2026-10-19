import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { en, I18nProvider, LANG_STORAGE_KEY, safetyText } from "../../i18n";
import type { Lang } from "../../i18n";
import { patchImageUrl } from "../../services/api";
import type { AttentionSummary } from "../../services/api";
import { INFERENCE_ID, attentionSummaryFor, safetyTextsFor } from "./fixtures";
import { TopPatchGallery } from "./TopPatchGallery";

interface RenderOptions {
  lang?: Lang;
  onShowInViewer?: (rect: { x: number; y: number; width: number; height: number }) => void;
  focusedRank?: number | null;
  inferenceId?: string;
}

function galleryElement(summary: AttentionSummary, options: RenderOptions = {}) {
  return (
    <I18nProvider>
      <TopPatchGallery
        summary={summary}
        inferenceId={options.inferenceId ?? INFERENCE_ID}
        onShowInViewer={options.onShowInViewer ?? (() => undefined)}
        focusedRank={options.focusedRank}
        texts={safetyTextsFor(options.lang ?? "en")}
      />
    </I18nProvider>
  );
}

function renderGallery(summary: AttentionSummary, options: RenderOptions = {}) {
  window.localStorage.setItem(LANG_STORAGE_KEY, options.lang ?? "en");
  return render(galleryElement(summary, options));
}

beforeEach(() => {
  window.localStorage.clear();
});

afterEach(() => {
  cleanup();
  window.localStorage.clear();
});

describe("TopPatchGallery", () => {
  it("shows eight lazy tiles from the patch-image endpoint at size 128 with rank alt text", () => {
    renderGallery(attentionSummaryFor({ n: 40 }));
    const grid = screen.getByTestId("gallery");
    const images = [...within(grid).getAllByRole("img")] as HTMLImageElement[];
    expect(images).toHaveLength(8);
    images.forEach((img, i) => {
      expect(img).toHaveAttribute("loading", "lazy");
      expect(img.getAttribute("src")).toBe(patchImageUrl(INFERENCE_ID, i, 128));
      expect(img.getAttribute("src")).toContain("size=128");
      expect(img).toHaveAttribute("alt", `Patch rank ${i + 1} of 40`);
    });
    const tile = screen.getByTestId("gallery-tile-1");
    expect(tile).toHaveTextContent("#1");
    expect(tile).toHaveTextContent("top 2.50%");
    expect(tile).toHaveTextContent("x 1,000, y 2,000");
    expect(screen.getByTestId("gallery-show-1")).toHaveTextContent(en["gallery.show_in_viewer"]);
  });

  it("keeps the four least-attended patches in a collapsed details", () => {
    renderGallery(attentionSummaryFor({ n: 40 }));
    const least = screen.getByTestId("gallery-least");
    expect(least.tagName).toBe("DETAILS");
    expect(least).not.toHaveAttribute("open");
    const images = [...within(least).getAllByRole("img")] as HTMLImageElement[];
    expect(images).toHaveLength(4);
    expect(images.map((img) => img.getAttribute("src"))).toEqual(
      [39, 38, 37, 36].map((index) => patchImageUrl(INFERENCE_ID, index, 128)),
    );
    expect(within(least).getByText(en["gallery.least"])).toBeInTheDocument();
    expect(within(least).queryByText(en["gallery.least_overlap_note"])).not.toBeInTheDocument();
  });

  it("emits the patch rectangle for Show in viewer and marks the tile as current", () => {
    const onShowInViewer = vi.fn();
    renderGallery(attentionSummaryFor({ n: 40 }), { onShowInViewer });
    expect(screen.getByTestId("gallery-tile-1")).not.toHaveAttribute("aria-current");

    fireEvent.click(screen.getByTestId("gallery-show-1"));
    expect(onShowInViewer).toHaveBeenCalledWith({ x: 1000, y: 2000, width: 256, height: 256 });
    expect(screen.getByTestId("gallery-tile-1")).toHaveAttribute("aria-current", "true");
    expect(screen.getByTestId("gallery-tile-2")).not.toHaveAttribute("aria-current");

    fireEvent.click(screen.getByTestId("gallery-show-3"));
    expect(screen.getByTestId("gallery-tile-3")).toHaveAttribute("aria-current", "true");
    expect(screen.getByTestId("gallery-tile-1")).not.toHaveAttribute("aria-current");
  });

  it("lets the parent decide the current tile through focusedRank", () => {
    renderGallery(attentionSummaryFor({ n: 40 }), { focusedRank: 4 });
    expect(screen.getByTestId("gallery-tile-4")).toHaveAttribute("aria-current", "true");
    fireEvent.click(screen.getByTestId("gallery-show-1"));
    expect(screen.getByTestId("gallery-tile-1")).not.toHaveAttribute("aria-current");
    expect(screen.getByTestId("gallery-tile-4")).toHaveAttribute("aria-current", "true");
  });

  it("forgets the last-sent tile when the inference changes", () => {
    const summary = attentionSummaryFor({ n: 40 });
    const { rerender } = renderGallery(summary);
    fireEvent.click(screen.getByTestId("gallery-show-2"));
    expect(screen.getByTestId("gallery-tile-2")).toHaveAttribute("aria-current", "true");
    const other = "inf_fedcba9876543210";
    rerender(galleryElement(attentionSummaryFor({ n: 40, inferenceId: other }), { inferenceId: other }));
    expect(screen.getByTestId("gallery-tile-2")).not.toHaveAttribute("aria-current");
  });

  it("adds a compact tab per class with four tiles each only when contribution_top exists", () => {
    const without = renderGallery(attentionSummaryFor({ n: 40, contribution: false }));
    expect(screen.queryByTestId("gallery-contribution-tabs")).not.toBeInTheDocument();
    expect(screen.queryByRole("tablist")).not.toBeInTheDocument();
    without.unmount();

    renderGallery(attentionSummaryFor({ n: 40, contribution: true }));
    const tabs = screen.getByTestId("gallery-contribution-tabs");
    const tabButtons = within(tabs).getAllByRole("tab");
    expect(tabButtons.map((tab) => tab.textContent)).toEqual(["Most LUAD-supporting", "Most LUSC-supporting"]);
    // Both panels stay mounted (the inactive one is hidden), four tiles each.
    const panels = within(tabs).getAllByRole("tabpanel", { hidden: true });
    expect(panels).toHaveLength(2);
    for (const panel of panels) {
      expect(within(panel).getAllByRole("img", { hidden: true })).toHaveLength(4);
    }
    // Switching tabs shows the other class and keeps unique test ids.
    fireEvent.click(tabButtons[1]);
    expect(within(tabs).getAllByRole("tabpanel")).toHaveLength(1);
    expect(screen.getByTestId("gallery-contribution-LUSC-tile-1")).toBeInTheDocument();
    expect(screen.getByTestId("gallery-tile-1")).toBeInTheDocument();
  });

  it("captions the gallery with the backend safety text that says association, not localisation", () => {
    renderGallery(attentionSummaryFor());
    const note = screen.getByTestId("gallery-note");
    expect(note).toHaveTextContent(safetyText(safetyTextsFor("en"), "gallery_note") as string);
    expect(note.textContent).toContain("association, not localisation");
    expect(note.textContent).toContain("pathologist must review the full slide");
  });

  it("flags the unreviewed Vietnamese caption", () => {
    renderGallery(attentionSummaryFor(), { lang: "vi" });
    expect(within(screen.getByTestId("gallery-note")).getByTestId("unverified-marker")).toBeInTheDocument();
  });

  it("renders a single tile for one patch and still keeps the least-attended details", () => {
    renderGallery(attentionSummaryFor({ n: 1 }));
    const grid = screen.getByTestId("gallery");
    expect(within(grid).getAllByRole("img")).toHaveLength(1);
    expect(screen.getByTestId("gallery-tile-1")).toHaveTextContent("top 100.00%");
    expect(screen.getByTestId("gallery-tile-1").querySelector("img")).toHaveAttribute("alt", "Patch rank 1 of 1");
    const least = screen.getByTestId("gallery-least");
    expect(within(least).getByText(en["gallery.least_overlap_note"])).toBeInTheDocument();
  });

  it("opens the least-attended list with the overlap note when the two lists can share patches", () => {
    renderGallery(attentionSummaryFor({ n: 10 }));
    const least = screen.getByTestId("gallery-least");
    const body = [...least.children].filter((child) => child.tagName !== "SUMMARY");
    expect(body[0]).toHaveTextContent(en["gallery.least_overlap_note"]);
    expect(within(least).getAllByRole("img", { hidden: true })).toHaveLength(4);
    expect(within(screen.getByTestId("gallery")).getAllByRole("img")).toHaveLength(8);
  });

  it("swaps a failed image for the unavailable box while the controls stay usable", () => {
    const onShowInViewer = vi.fn();
    renderGallery(attentionSummaryFor(), { onShowInViewer });
    const tile = screen.getByTestId("gallery-tile-1");
    fireEvent.error(tile.querySelector("img") as HTMLImageElement);
    expect(tile.querySelector("img")).toBeNull();
    expect(within(tile).getByText(en["gallery.image_unavailable"])).toBeInTheDocument();
    expect(tile).toHaveTextContent("#1");
    expect(tile).toHaveTextContent("x 1,000, y 2,000");
    fireEvent.click(within(tile).getByTestId("gallery-show-1"));
    expect(onShowInViewer).toHaveBeenCalledTimes(1);
    // Only that tile is affected.
    expect(screen.getByTestId("gallery-tile-2").querySelector("img")).not.toBeNull();
  });

  it("shows the unavailable box instead of throwing when the inference id is not valid", () => {
    renderGallery(attentionSummaryFor(), { inferenceId: "../../etc/passwd" });
    const tile = screen.getByTestId("gallery-tile-1");
    expect(tile.querySelector("img")).toBeNull();
    expect(within(tile).getByText(en["gallery.image_unavailable"])).toBeInTheDocument();
  });
});
