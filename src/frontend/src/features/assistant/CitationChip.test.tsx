import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { I18nProvider } from "../../i18n";
import { CitationChip, CitationChips } from "./CitationChip";
import { EvidenceDrawerProvider, useEvidenceDrawer } from "./EvidenceDrawerContext";
import { parseAnswer } from "./parseAnswer";
import insightGeneratedEn from "./__fixtures__/answers/insight_generated_en.json";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function Probe() {
  const { state } = useEvidenceDrawer();
  return (
    <div data-testid="probe" data-open={String(state.open)} data-n={String(state.n)} data-key={state.answerKey ?? ""} />
  );
}

describe("CitationChip", () => {
  it("carries the n-title-year aria-label", () => {
    const answer = parseAnswer(insightGeneratedEn);
    render(
      <I18nProvider>
        <EvidenceDrawerProvider>
          <CitationChip answerKey="key-1" answer={answer} n={1} />
        </EvidenceDrawerProvider>
      </I18nProvider>,
    );
    expect(screen.getByTestId("cite-chip-1").getAttribute("aria-label")).toContain("Non-Small Cell Lung Cancer Treatment");
    expect(screen.getByTestId("cite-chip-1").getAttribute("aria-label")).toContain("2026");
  });

  it("opens item n on click with the invoker", () => {
    const answer = parseAnswer(insightGeneratedEn);
    render(
      <I18nProvider>
        <EvidenceDrawerProvider>
          <CitationChip answerKey="key-1" answer={answer} n={2} />
          <Probe />
        </EvidenceDrawerProvider>
      </I18nProvider>,
    );
    fireEvent.click(screen.getByTestId("cite-chip-2"));
    expect(screen.getByTestId("probe").getAttribute("data-open")).toBe("true");
    expect(screen.getByTestId("probe").getAttribute("data-n")).toBe("2");
    expect(screen.getByTestId("probe").getAttribute("data-key")).toBe("key-1");
  });

  it("merged brackets give two buttons", () => {
    const answer = parseAnswer(insightGeneratedEn);
    render(
      <I18nProvider>
        <EvidenceDrawerProvider>
          <CitationChips answerKey="key-1" answer={answer} cites={[1, 3]} />
        </EvidenceDrawerProvider>
      </I18nProvider>,
    );
    expect(screen.getByTestId("cite-chip-1")).toHaveTextContent("[1]");
    expect(screen.getByTestId("cite-chip-3")).toHaveTextContent("[3]");
  });
});
