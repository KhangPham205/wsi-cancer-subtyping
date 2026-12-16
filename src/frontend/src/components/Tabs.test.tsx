import { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { RIGHT_TAB_STORAGE_KEY, Tabs } from "./Tabs";

function Counter() {
  const [n, setN] = useState(0);
  return (
    <button type="button" data-testid="counter" onClick={() => setN((v) => v + 1)}>
      count {n}
    </button>
  );
}

const TABS = [
  { id: "processing", label: "Processing", panel: <Counter /> },
  { id: "analysis", label: "AI Analysis", panel: <p>analysis body</p> },
  { id: "screening", label: "Screening", panel: <p>screening body</p> },
];

function renderTabs(options: { persist?: boolean } = {}) {
  const storageKey = options.persist === false ? undefined : RIGHT_TAB_STORAGE_KEY;
  return render(<Tabs tabs={TABS} storageKey={storageKey} defaultId="processing" ariaLabel="Right column" />);
}

beforeEach(() => {
  window.localStorage.clear();
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("Tabs", () => {
  it("aria roles and keyboard", () => {
    renderTabs();
    expect(screen.getByRole("tablist", { name: "Right column" })).toBeInTheDocument();
    const tabs = screen.getAllByRole("tab");
    expect(tabs).toHaveLength(3);

    const processing = screen.getByTestId("right-tab-processing");
    const analysis = screen.getByTestId("right-tab-analysis");
    const screening = screen.getByTestId("right-tab-screening");
    expect(processing).toHaveAttribute("aria-selected", "true");
    expect(processing).toHaveAttribute("tabindex", "0");
    expect(analysis).toHaveAttribute("aria-selected", "false");
    expect(analysis).toHaveAttribute("tabindex", "-1");
    expect(processing).toHaveAttribute("aria-controls", screen.getByTestId("right-panel-processing").id);
    expect(screen.getByTestId("right-panel-processing")).toHaveAttribute("role", "tabpanel");
    expect(screen.getByTestId("right-panel-processing")).toHaveAttribute("aria-labelledby", processing.id);

    // ArrowRight moves selection and focus, ArrowLeft wraps from the first tab to the last.
    fireEvent.keyDown(processing, { key: "ArrowRight" });
    expect(analysis).toHaveAttribute("aria-selected", "true");
    expect(analysis).toHaveAttribute("tabindex", "0");
    expect(analysis).toHaveFocus();
    expect(processing).toHaveAttribute("tabindex", "-1");

    fireEvent.keyDown(analysis, { key: "ArrowLeft" });
    fireEvent.keyDown(processing, { key: "ArrowLeft" });
    expect(screening).toHaveAttribute("aria-selected", "true");
    expect(screening).toHaveFocus();

    // ArrowRight wraps from the last tab to the first; Home and End jump.
    fireEvent.keyDown(screening, { key: "ArrowRight" });
    expect(processing).toHaveAttribute("aria-selected", "true");
    fireEvent.keyDown(processing, { key: "End" });
    expect(screening).toHaveAttribute("aria-selected", "true");
    expect(screening).toHaveFocus();
    fireEvent.keyDown(screening, { key: "Home" });
    expect(processing).toHaveAttribute("aria-selected", "true");
    expect(processing).toHaveFocus();

    // An unrelated key does nothing.
    fireEvent.keyDown(processing, { key: "a" });
    expect(processing).toHaveAttribute("aria-selected", "true");
  });

  it("persists active tab", () => {
    const first = renderTabs();
    fireEvent.click(screen.getByTestId("right-tab-analysis"));
    expect(window.localStorage.getItem("wsi.rightTab")).toBe("analysis");
    first.unmount();

    renderTabs();
    expect(screen.getByTestId("right-tab-analysis")).toHaveAttribute("aria-selected", "true");
  });

  it("falls back to the default tab for an unknown stored value", () => {
    window.localStorage.setItem("wsi.rightTab", "<script>alert(1)</script>");
    renderTabs();
    expect(screen.getByTestId("right-tab-processing")).toHaveAttribute("aria-selected", "true");
  });

  it("falls back to the default tab when localStorage throws", () => {
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    renderTabs();
    expect(screen.getByTestId("right-tab-processing")).toHaveAttribute("aria-selected", "true");
    // Selection still works in memory when persistence fails.
    fireEvent.click(screen.getByTestId("right-tab-analysis"));
    expect(screen.getByTestId("right-tab-analysis")).toHaveAttribute("aria-selected", "true");
  });

  it("does not persist when storageKey is omitted", () => {
    renderTabs({ persist: false });
    fireEvent.click(screen.getByTestId("right-tab-analysis"));
    expect(window.localStorage.getItem("wsi.rightTab")).toBeNull();
  });

  it("inactive panels stay mounted but hidden", () => {
    renderTabs();
    fireEvent.click(screen.getByTestId("counter"));
    fireEvent.click(screen.getByTestId("counter"));
    expect(screen.getByTestId("counter")).toHaveTextContent("count 2");

    const processingPanel = screen.getByTestId("right-panel-processing");
    const analysisPanel = screen.getByTestId("right-panel-analysis");
    expect(processingPanel).not.toHaveAttribute("hidden");
    expect(analysisPanel).toHaveAttribute("hidden");
    expect(screen.getByTestId("right-panel-screening")).toHaveAttribute("hidden");

    fireEvent.click(screen.getByTestId("right-tab-analysis"));
    expect(processingPanel).toHaveAttribute("hidden");
    expect(analysisPanel).not.toHaveAttribute("hidden");

    // The hidden panel's child kept its state: it was never unmounted.
    fireEvent.click(screen.getByTestId("right-tab-processing"));
    expect(screen.getByTestId("counter")).toHaveTextContent("count 2");
  });

  it("renders the compact variant with its own modifier class", () => {
    render(<Tabs tabs={TABS} defaultId="analysis" variant="compact" ariaLabel="Contribution" />);
    expect(screen.getByTestId("right-tab-analysis")).toHaveClass("tabs__tab--compact");
    expect(screen.getByTestId("right-tab-analysis")).toHaveAttribute("aria-selected", "true");
  });

  it("an external select request switches tabs without changing click behaviour", () => {
    const { rerender } = render(
      <Tabs tabs={TABS} storageKey={RIGHT_TAB_STORAGE_KEY} defaultId="processing" ariaLabel="Right column" />,
    );
    expect(screen.getByTestId("right-tab-processing")).toHaveAttribute("aria-selected", "true");
    rerender(
      <Tabs
        tabs={TABS}
        storageKey={RIGHT_TAB_STORAGE_KEY}
        defaultId="processing"
        ariaLabel="Right column"
        selectRequest={{ id: "screening", nonce: 1 }}
      />,
    );
    expect(screen.getByTestId("right-tab-screening")).toHaveAttribute("aria-selected", "true");
    // A repeated render with the same nonce does not fight the user's own clicks.
    fireEvent.click(screen.getByTestId("right-tab-analysis"));
    expect(screen.getByTestId("right-tab-analysis")).toHaveAttribute("aria-selected", "true");
    rerender(
      <Tabs
        tabs={TABS}
        storageKey={RIGHT_TAB_STORAGE_KEY}
        defaultId="processing"
        ariaLabel="Right column"
        selectRequest={{ id: "screening", nonce: 1 }}
      />,
    );
    expect(screen.getByTestId("right-tab-analysis")).toHaveAttribute("aria-selected", "true");
  });
});
