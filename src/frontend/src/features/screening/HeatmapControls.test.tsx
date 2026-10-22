import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { en, I18nProvider, LANG_STORAGE_KEY, safetyText, vi as viCatalogue } from "../../i18n";
import type { Lang } from "../../i18n";
import type { AttentionSummary } from "../../services/api";
import { HeatmapControls } from "./HeatmapControls";
import { PUOR_STOPS, VIRIDIS_STOPS, attentionSummaryFor, heatmapStub, safetyTextsFor } from "./fixtures";
import type { HeatmapController } from "./useHeatmap";

function renderControls(
  summary: AttentionSummary,
  heatmap: HeatmapController,
  options: { lang?: Lang; unavailableReason?: string | null } = {},
) {
  const lang = options.lang ?? "en";
  window.localStorage.setItem(LANG_STORAGE_KEY, lang);
  return render(
    <I18nProvider>
      <HeatmapControls
        summary={summary}
        heatmap={heatmap}
        unavailableReason={options.unavailableReason ?? null}
        texts={safetyTextsFor(lang)}
      />
    </I18nProvider>,
  );
}

beforeEach(() => {
  window.localStorage.clear();
});

afterEach(() => {
  cleanup();
  window.localStorage.clear();
});

describe("HeatmapControls", () => {
  it("is off by default and requests no PNG until the user switches it on", () => {
    const setEnabled = vi.fn();
    const heatmap = heatmapStub({ setEnabled });
    const { container } = renderControls(attentionSummaryFor(), heatmap);

    const toggle = screen.getByTestId("heatmap-toggle");
    expect(toggle).toHaveAttribute("role", "switch");
    expect(toggle).toHaveAttribute("aria-checked", "false");
    expect(container.querySelector("img")).toBeNull();

    fireEvent.click(toggle);
    expect(setEnabled).toHaveBeenCalledWith(true);

    expect(screen.getByTestId("heatmap-opacity")).toHaveAttribute("min", "0");
    expect(screen.getByTestId("heatmap-opacity")).toHaveAttribute("max", "1");
    expect(screen.getByTestId("heatmap-opacity")).toHaveAttribute("step", "0.05");
    expect((screen.getByTestId("heatmap-outlines") as HTMLInputElement).checked).toBe(true);
    const topPct = screen.getByTestId("heatmap-top-pct") as HTMLSelectElement;
    expect([...topPct.options].map((o) => o.value)).toEqual(["100", "50", "20", "10"]);
    expect([...topPct.options].map((o) => o.textContent)).toEqual(["100%", "50%", "20%", "10%"]);
  });

  it("offers a contribution layer only when the summary has one, and fixes the norm for it", () => {
    const withoutContribution = renderControls(attentionSummaryFor({ contribution: false }), heatmapStub());
    let layer = screen.getByTestId("heatmap-layer") as HTMLSelectElement;
    expect([...layer.options].map((o) => o.textContent)).toEqual(["Attention"]);
    withoutContribution.unmount();

    const setLayer = vi.fn();
    const heatmap = heatmapStub({ setLayer });
    const summary = attentionSummaryFor({ contribution: true });
    const first = renderControls(summary, heatmap);
    layer = screen.getByTestId("heatmap-layer") as HTMLSelectElement;
    expect([...layer.options].map((o) => o.textContent)).toEqual([
      "Attention",
      "Contribution to LUAD",
      "Contribution to LUSC",
    ]);
    expect(screen.getByTestId("heatmap-norm")).not.toBeDisabled();
    expect(screen.queryByText(en["heatmap.norm_fixed_hint"])).not.toBeInTheDocument();
    first.unmount();

    renderControls(summary, heatmapStub({ state: { layer: "contribution:LUAD" } }));
    expect(screen.getByTestId("heatmap-norm")).toBeDisabled();
    expect(screen.getByText(en["heatmap.norm_fixed_hint"])).toBeInTheDocument();
    expect(screen.getByTestId("heatmap-norm")).toHaveAttribute("title", en["heatmap.norm_fixed_hint"]);
  });

  it("calls the matching setter for opacity, top percent, layer, scale and outlines", () => {
    const setters = {
      setOpacity: vi.fn(),
      setTopPct: vi.fn(),
      setLayer: vi.fn(),
      setNorm: vi.fn(),
      setShowOutlines: vi.fn(),
    };
    renderControls(attentionSummaryFor({ contribution: true }), heatmapStub(setters));

    const opacity = screen.getByTestId("heatmap-opacity");
    expect(opacity).toHaveAttribute("aria-valuetext", "50%");
    fireEvent.change(opacity, { target: { value: "0.75" } });
    expect(setters.setOpacity).toHaveBeenLastCalledWith(0.75);

    fireEvent.change(screen.getByTestId("heatmap-top-pct"), { target: { value: "10" } });
    expect(setters.setTopPct).toHaveBeenCalledWith(10);

    fireEvent.change(screen.getByTestId("heatmap-layer"), { target: { value: "contribution:LUAD" } });
    expect(setters.setLayer).toHaveBeenCalledWith("contribution:LUAD");

    fireEvent.change(screen.getByTestId("heatmap-norm"), { target: { value: "linear" } });
    expect(setters.setNorm).toHaveBeenCalledWith("linear");

    fireEvent.click(screen.getByTestId("heatmap-outlines"));
    expect(setters.setShowOutlines).toHaveBeenCalledWith(false);
  });

  it("reads the opacity as a percentage in the readout and in aria-valuetext", () => {
    renderControls(attentionSummaryFor(), heatmapStub({ state: { opacity: 0.75 } }));
    expect(screen.getByTestId("heatmap-opacity")).toHaveAttribute("aria-valuetext", "75%");
    expect(screen.getByTestId("heatmap-opacity-readout")).toHaveTextContent("75%");
  });

  it("draws the legend from the nine stops, with the stats line and the near-uniform note", () => {
    const { rerender } = renderControls(attentionSummaryFor({ n: 1234, nearUniform: false }), heatmapStub());
    const legend = screen.getByTestId("heatmap-legend");
    const bar = within(legend).getByTestId("heatmap-legend-bar");
    const style = bar.getAttribute("style") ?? "";
    for (const stop of VIRIDIS_STOPS) {
      expect(style).toContain(stop);
    }
    expect(within(legend).getByText(en["heatmap.legend.low"])).toBeInTheDocument();
    expect(within(legend).getByText(en["heatmap.legend.high"])).toBeInTheDocument();
    expect(within(legend).getByText(en["heatmap.legend.norm_rank"])).toBeInTheDocument();

    // stats: effective patches 18.4 of 1,234 and the top-10% mass 41.2%.
    expect(screen.getByTestId("heatmap-stats")).toHaveTextContent(
      "Effective patches 18 of 1,234 · the top 10% of patches hold 41.2% of attention",
    );
    expect(screen.queryByTestId("heatmap-near-uniform")).not.toBeInTheDocument();

    rerender(
      <I18nProvider>
        <HeatmapControls
          summary={attentionSummaryFor({ n: 1234, nearUniform: true })}
          heatmap={heatmapStub()}
          unavailableReason={null}
          texts={safetyTextsFor("en")}
        />
      </I18nProvider>,
    );
    expect(screen.getByTestId("heatmap-near-uniform")).toHaveTextContent(en["heatmap.near_uniform"]);
  });

  it("labels the contribution legend with its two directions and the symmetric scale", () => {
    renderControls(attentionSummaryFor({ contribution: true }), heatmapStub({ state: { layer: "contribution:LUSC" } }));
    const legend = screen.getByTestId("heatmap-legend");
    const style = within(legend).getByTestId("heatmap-legend-bar").getAttribute("style") ?? "";
    for (const stop of PUOR_STOPS) {
      expect(style).toContain(stop);
    }
    expect(within(legend).getByText("Supports LUSC")).toBeInTheDocument();
    expect(within(legend).getByText(en["heatmap.legend.neg"])).toBeInTheDocument();
    expect(within(legend).getByText(en["heatmap.legend.norm_symmetric"])).toBeInTheDocument();
  });

  it("captions the heatmap with the backend safety text, and the contribution note for a contribution layer", () => {
    const first = renderControls(attentionSummaryFor({ contribution: true }), heatmapStub());
    const note = safetyText(safetyTextsFor("en"), "heatmap_note") as string;
    expect(screen.getByTestId("heatmap-note")).toHaveTextContent(note);
    expect(screen.getByTestId("heatmap-note").textContent).toContain("association, not");
    first.unmount();

    renderControls(attentionSummaryFor({ contribution: true }), heatmapStub({ state: { layer: "contribution:LUAD" } }));
    const contribution = safetyText(safetyTextsFor("en"), "contribution_note", {
      class_a: "LUAD",
      class_b: "LUSC",
    }) as string;
    expect(contribution).toContain("LUAD-vs-LUSC");
    expect(screen.getByTestId("heatmap-note")).toHaveTextContent(contribution);
  });

  it("replaces the whole control set with one unavailable box carrying the reason", () => {
    renderControls(attentionSummaryFor(), heatmapStub(), { unavailableReason: "attention_missing" });
    const box = screen.getByTestId("heatmap-unavailable");
    expect(box).toHaveClass("analysis-unavailable");
    expect(box).toHaveTextContent(`Heatmap unavailable (${en["heatmap.reason.attention_missing"]})`);
    expect(screen.queryByTestId("heatmap-toggle")).not.toBeInTheDocument();
    expect(screen.queryByTestId("heatmap-layer")).not.toBeInTheDocument();
    expect(screen.queryByTestId("heatmap-opacity")).not.toBeInTheDocument();
  });

  it("shows an unknown reason code as it is rather than hiding it", () => {
    renderControls(attentionSummaryFor(), heatmapStub(), { unavailableReason: "something_new" });
    expect(screen.getByTestId("heatmap-unavailable")).toHaveTextContent("Heatmap unavailable (something_new)");
  });

  it("marks the switch busy with a status line while the PNG decodes", () => {
    renderControls(attentionSummaryFor(), heatmapStub({ state: { enabled: true }, imageStatus: "loading" }));
    const toggle = screen.getByTestId("heatmap-toggle");
    expect(toggle).toHaveAttribute("aria-checked", "true");
    expect(toggle).toHaveAttribute("aria-busy", "true");
    const status = screen.getByRole("status");
    expect(status).toHaveTextContent(en["heatmap.loading"]);
  });

  it("is not busy once the image is ready, and shows the retry hint on a load error", () => {
    const ready = renderControls(attentionSummaryFor(), heatmapStub({ state: { enabled: true }, imageStatus: "ready" }));
    expect(screen.getByTestId("heatmap-toggle")).not.toHaveAttribute("aria-busy", "true");
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
    ready.unmount();

    renderControls(attentionSummaryFor(), heatmapStub({ state: { enabled: true }, imageStatus: "error" }));
    expect(screen.getByTestId("heatmap-image-error")).toHaveTextContent(en["heatmap.image_error"]);
    expect(screen.getByTestId("heatmap-toggle")).toBeInTheDocument();
  });

  it("renders the Vietnamese catalogue and flags the unreviewed safety caption", () => {
    renderControls(attentionSummaryFor(), heatmapStub(), { lang: "vi" });
    expect(screen.getByText(viCatalogue["heatmap.toggle"])).toBeInTheDocument();
    expect(screen.getByTestId("heatmap-note")).toHaveTextContent(
      safetyText(safetyTextsFor("vi"), "heatmap_note") as string,
    );
    expect(within(screen.getByTestId("heatmap-note")).getByTestId("unverified-marker")).toBeInTheDocument();
  });

  it("never renders a gradient from a stop that is not a plain colour", () => {
    const summary = attentionSummaryFor();
    summary.legend.attention.stops = ["red); background: url(//evil", ...VIRIDIS_STOPS];
    renderControls(summary, heatmapStub());
    const style = screen.getByTestId("heatmap-legend-bar").getAttribute("style") ?? "";
    expect(style).not.toContain("evil");
    expect(style).toContain(VIRIDIS_STOPS[0]);
  });
});
