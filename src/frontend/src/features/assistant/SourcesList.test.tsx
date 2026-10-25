import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { I18nProvider } from "../../i18n";
import { EvidenceDrawerProvider, useEvidenceDrawer } from "./EvidenceDrawerContext";
import { parseAnswer } from "./parseAnswer";
import { SourcesList } from "./SourcesList";
import followupFallbackEn from "./__fixtures__/answers/followup_fallback_en.json";
import insightGeneratedEn from "./__fixtures__/answers/insight_generated_en.json";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function Probe() {
  const { state } = useEvidenceDrawer();
  return <div data-testid="probe" data-open={String(state.open)} data-n={String(state.n)} />;
}

describe("SourcesList", () => {
  it("prints the citation verbatim with publisher, year and licence badge", () => {
    const answer = parseAnswer(insightGeneratedEn);
    render(
      <I18nProvider>
        <EvidenceDrawerProvider>
          <SourcesList answer={answer} answerKey="key-1" />
        </EvidenceDrawerProvider>
      </I18nProvider>,
    );
    expect(screen.getByTestId("sources-list").textContent).toContain(
      "National Cancer Institute. Non-Small Cell Lung Cancer Treatment. 2026.",
    );
    expect(screen.getByTestId("sources-list").textContent).toContain("NCI (free of copyright)");
  });

  it("lists uncited items separately and opens n on click", () => {
    const answer = parseAnswer(followupFallbackEn);
    render(
      <I18nProvider>
        <EvidenceDrawerProvider>
          <SourcesList answer={answer} answerKey="key-2" />
          <Probe />
        </EvidenceDrawerProvider>
      </I18nProvider>,
    );
    expect(screen.getByTestId("sources-list").textContent).toContain("Retrieved but not cited");
    const opener = screen.getByTestId("source-item-1").querySelector("button");
    expect(opener).not.toBeNull();
    fireEvent.click(opener as HTMLButtonElement);
    expect(screen.getByTestId("probe").getAttribute("data-open")).toBe("true");
    expect(screen.getByTestId("probe").getAttribute("data-n")).toBe("1");
  });
});
