import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { I18nProvider, LANG_STORAGE_KEY } from "../../i18n";
import { ApiError } from "../../services/api";
import type { Lang } from "../../i18n";
import { ScreeningTab } from "./ScreeningTab";
import type { ScreeningTabProps } from "./ScreeningTab";
import type { ScreeningTabData } from "./useScreeningTabData";
import {
  attentionSummaryFor,
  heatmapStub,
  safetyTextsFor,
  syntheticScreening,
  viewFor,
} from "./fixtures";
import { SCREENING_STATE_PRECEDENCE } from "./screeningState";
import type { ScreeningStateName, ScreeningStateInput } from "./screeningState";
import screeningCss from "../../styles/screening.css?raw";
import { en } from "../../i18n";

const ABOUT_BODY = {
  schema_version: "about-data/1",
  acknowledgement: "Acknowledgement text served by the backend.",
  gdc_citation: "Citation text served by the backend.",
};

beforeEach(() => {
  window.localStorage.clear();
  vi.stubGlobal(
    "fetch",
    vi.fn(() =>
      Promise.resolve(new Response(JSON.stringify(ABOUT_BODY), { status: 200, headers: { "Content-Type": "application/json" } })),
    ),
  );
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.localStorage.clear();
});

/** Tab props for the derived D-36 row `state`, assembled from the same fixtures the component tests use. */
function tabProps(
  state: ScreeningStateName,
  overrides: Partial<ScreeningStateInput> = {},
  lang: Lang = "en",
): ScreeningTabProps {
  const { view, input } = viewFor(state, overrides, lang);
  const ready = state === "ready";
  const data: ScreeningTabData = {
    view,
    texts: input.texts,
    textsError: input.textsError,
    screening: input.screening,
    screeningError: input.screeningError,
    card: input.card,
    cardError: input.cardError,
    summary: ready ? attentionSummaryFor({ contribution: true }) : null,
    summaryError: input.summaryError,
    heatmap: heatmapStub(),
  };
  return { selection: input.selection, data, onShowInViewer: () => undefined };
}

function renderTab(props: ScreeningTabProps, lang: Lang = "en", extra?: ReactNode) {
  window.localStorage.setItem(LANG_STORAGE_KEY, lang);
  return render(
    <I18nProvider>
      <ScreeningTab {...props} />
      {extra}
    </I18nProvider>,
  );
}

/** Position of `later` after `earlier` in document order. */
function follows(earlier: HTMLElement, later: HTMLElement): boolean {
  return Boolean(earlier.compareDocumentPosition(later) & Node.DOCUMENT_POSITION_FOLLOWING);
}

describe("ScreeningTab tracer", () => {
  it("composes banner, sections and their contents in order", async () => {
    renderTab(tabProps("ready"));

    const root = screen.getByTestId("screening-tab");
    expect(root).toHaveClass("screening-panel");

    const ordered = [
      screen.getByTestId("screening-banner"),
      screen.getByTestId("screening-synthetic-banner"),
      screen.getByTestId("screening-headline"),
      screen.getByTestId("overview-thumbs"),
      screen.getByTestId("heatmap-controls"),
      screen.getByTestId("gallery-section"),
      screen.getByTestId("modelcard"),
      screen.getByTestId("about-data"),
    ];
    for (let i = 1; i < ordered.length; i += 1) {
      expect(follows(ordered[i - 1], ordered[i])).toBe(true);
    }
    expect(screen.getByTestId("screening-banner")).toHaveAttribute("role", "note");
    expect(screen.queryByTestId("screening-assistant-slot")).not.toBeInTheDocument();
    // About data fetches once on mount and renders what the backend served.
    expect(await screen.findByTestId("about-data-acknowledgement")).toHaveTextContent(ABOUT_BODY.acknowledgement);
  });

  it("uses the backend banner and synthetic_watermark safety texts verbatim", () => {
    renderTab(tabProps("ready"));
    const texts = safetyTextsFor("en").texts;
    expect(screen.getByTestId("screening-banner")).toHaveTextContent(texts.banner);
    expect(screen.getByTestId("screening-synthetic-banner")).toHaveTextContent(texts.synthetic_watermark);
  });

  it("a real (non-synthetic) ready result shows no synthetic banner", () => {
    renderTab(tabProps("ready", { screening: { ...syntheticScreening(), synthetic: false, honesty_level: "TRAINED-ON-REAL" } }));
    expect(screen.queryByTestId("screening-synthetic-banner")).not.toBeInTheDocument();
    expect(screen.getByTestId("screening-banner")).toBeInTheDocument();
  });

  it("the gallery's Show in viewer focuses the matching outline and hands the rectangle to the viewer", () => {
    const setFocused = vi.fn();
    const onShowInViewer = vi.fn();
    const props = tabProps("ready");
    props.data.heatmap = heatmapStub({ setFocused });
    props.onShowInViewer = onShowInViewer;
    renderTab(props);

    const tile = screen.getByTestId("gallery-tile-1");
    fireEvent.click(tile.querySelector("button") as HTMLButtonElement);

    expect(onShowInViewer).toHaveBeenCalledTimes(1);
    expect(onShowInViewer.mock.calls[0][0]).toEqual({ x: 1000, y: 2000, width: 256, height: 256 });
    expect(setFocused).toHaveBeenCalledWith(1);
  });
});

describe("ScreeningTab guarantees", () => {
  it("synthetic banner first: it directly follows the sticky banner and precedes the output", () => {
    renderTab(tabProps("ready"));
    const banner = screen.getByTestId("screening-banner");
    const synthetic = screen.getByTestId("screening-synthetic-banner");
    expect(banner.nextElementSibling).toBe(synthetic);
    expect(follows(synthetic, screen.getByTestId("screening-headline"))).toBe(true);
    expect(follows(synthetic, screen.getByTestId("overview-thumbs"))).toBe(true);
  });

  it("renders independently of assistantSlot", () => {
    // React ids differ between two roots; everything else must be byte-identical.
    const normalise = (html: string) => html.replace(/:r[0-9a-z]+:/g, ":r:");
    const bare = renderTab(tabProps("ready"));
    const bareHtml = normalise(bare.container.innerHTML);
    expect(screen.queryByTestId("screening-assistant-slot")).not.toBeInTheDocument();
    bare.unmount();

    const props = tabProps("ready");
    const rendered = render(
      <I18nProvider>
        <ScreeningTab {...props} assistantSlot={<p data-testid="slot-child">assistant content</p>} />
      </I18nProvider>,
    );
    const slot = screen.getByTestId("screening-assistant-slot");
    expect(slot).toContainElement(screen.getByTestId("slot-child"));
    slot.remove();
    expect(normalise(rendered.container.innerHTML)).toBe(bareHtml);
  });

  it.each(SCREENING_STATE_PRECEDENCE)("banner and About data render in the %s row", (state) => {
    renderTab(tabProps(state));
    const banner = screen.getByTestId("screening-banner");
    expect(banner).toHaveAttribute("role", "note");
    expect(banner.textContent?.trim().length).toBeGreaterThan(0);
    expect(screen.getByTestId("about-data")).toBeInTheDocument();
    if (state === "texts_unavailable") {
      // The safety texts are missing, so the banner falls back to the catalogue copy rather than disappearing.
      expect(banner).toHaveTextContent(en["screening.texts_unavailable"]);
    } else if (state !== "loading") {
      expect(banner).toHaveTextContent(safetyTextsFor("en").texts.banner);
    }
    if (state !== "ready") {
      expect(screen.queryByTestId("screening-synthetic-banner")).not.toBeInTheDocument();
      expect(screen.queryByTestId("overview-thumbs")).not.toBeInTheDocument();
      expect(screen.queryByTestId("heatmap-toggle")).not.toBeInTheDocument();
      expect(screen.queryByTestId("gallery-section")).not.toBeInTheDocument();
    }
  });

  it("heatmap surfaces carry the caption", () => {
    renderTab(tabProps("ready"));
    for (const id of ["overview-heatmap-caption", "heatmap-note", "gallery-note"]) {
      expect(screen.getByTestId(id).textContent).toContain("association, not");
    }
  });

  it("the heatmap-unavailable row replaces the controls by their unavailable box and drops the gallery", () => {
    const props = tabProps("ready", { summaryError: new ApiError("attention_missing", "heatmap_unavailable", 409) });
    props.data.summary = null;
    renderTab(props);
    expect(screen.getByTestId("heatmap-unavailable")).toBeInTheDocument();
    expect(screen.queryByTestId("heatmap-toggle")).not.toBeInTheDocument();
    expect(screen.queryByTestId("gallery-section")).not.toBeInTheDocument();
    expect(screen.getByTestId("screening-banner")).toBeInTheDocument();
  });

  it("[UI E4 long-text] the longer VI banner text renders in full inside the banner", () => {
    renderTab(tabProps("ready", {}, "vi"), "vi");
    const viBanner = safetyTextsFor("vi").texts.banner;
    const banner = screen.getByTestId("screening-banner");
    expect(banner.textContent).toContain(viBanner);
    expect(banner.getAttribute("style")).toBeNull();
  });

  it("[UI E5 long-text] the synthetic watermark renders in full in EN and VI", () => {
    for (const lang of ["en", "vi"] as const) {
      renderTab(tabProps("ready", {}, lang), lang);
      expect(screen.getByTestId("screening-synthetic-banner").textContent).toContain(
        safetyTextsFor(lang).texts.synthetic_watermark,
      );
      cleanup();
    }
  });

  it("[UI E4/E5 overflow] both banners wrap: no nowrap, no ellipsis, no fixed height, overflow-wrap anywhere", () => {
    for (const selector of [".screening-banner", ".screening-synthetic-banner"]) {
      const start = screeningCss.indexOf(`${selector} {`);
      expect(start, `${selector} rule exists`).toBeGreaterThanOrEqual(0);
      const body = screeningCss.slice(start, screeningCss.indexOf("}", start));
      expect(body).not.toMatch(/white-space:\s*nowrap/);
      expect(body).not.toMatch(/text-overflow/);
      expect(body).not.toMatch(/(^|[;\s])(height|max-height)\s*:/);
      expect(body).not.toMatch(/overflow\s*:\s*hidden/);
      expect(body).toMatch(/overflow-wrap:\s*anywhere/);
    }
    // The sticky banner stays sticky and grows with its text (no height declared).
    expect(screeningCss).toMatch(/\.screening-banner \{[^}]*position:\s*sticky/);
  });
});

describe("results sections", () => {
  const SECTIONS = ["summary", "heatmap", "assistant", "report", "model"];

  it("shows both banners above whichever section is open", () => {
    renderTab(tabProps("ready"));
    for (const id of SECTIONS) {
      fireEvent.click(screen.getByTestId(`results-tab-${id}`));
      expect(screen.getByTestId(`results-panel-${id}`)).toBeVisible();
      for (const other of SECTIONS.filter((s) => s !== id)) {
        expect(screen.getByTestId(`results-panel-${other}`)).not.toBeVisible();
      }
      expect(screen.getByTestId("screening-banner")).toBeVisible();
      expect(screen.getByTestId("screening-synthetic-banner")).toBeVisible();
    }
  });

  it("the summary's buttons open the heatmap, the assistant and the model section and move the focus there", () => {
    renderTab(tabProps("ready"));
    for (const [name, id] of [
      ["See what the model weighted", "heatmap"],
      ["Ask a question", "assistant"],
      ["All model details", "model"],
    ]) {
      fireEvent.click(screen.getByTestId("results-tab-summary"));
      fireEvent.click(screen.getByText(name));
      expect(screen.getByTestId(`results-panel-${id}`)).toBeVisible();
      expect(screen.getByTestId(`results-tab-${id}`)).toHaveFocus();
    }
    expect(screen.getByTestId("modelcard")).toHaveAttribute("open");
  });

  it("without a result the heatmap section says so and leads back to the summary", () => {
    renderTab(tabProps("no_inference"));
    fireEvent.click(screen.getByTestId("results-tab-heatmap"));
    expect(screen.getByTestId("heatmap-no-result")).toBeVisible();
    fireEvent.click(screen.getByText("Go to the summary"));
    expect(screen.getByTestId("screening-state-no_inference")).toBeVisible();
  });
});
