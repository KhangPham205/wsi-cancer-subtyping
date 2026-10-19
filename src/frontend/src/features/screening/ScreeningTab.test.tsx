import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { I18nProvider, LANG_STORAGE_KEY } from "../../i18n";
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
import type { ScreeningStateName, ScreeningStateInput } from "./screeningState";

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
  it("ScreeningTab composes the D-35 order", async () => {
    renderTab(tabProps("ready"));

    const root = screen.getByTestId("screening-tab");
    expect(root).toHaveClass("processing-panel", "screening-panel");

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
