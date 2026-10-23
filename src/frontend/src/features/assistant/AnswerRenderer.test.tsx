import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { I18nProvider } from "../../i18n";
import { AnswerRenderer } from "./AnswerRenderer";
import { EvidenceDrawerProvider, useEvidenceDrawer } from "./EvidenceDrawerContext";
import { parseAnswer } from "./parseAnswer";
import followupFallbackEn from "./__fixtures__/answers/followup_fallback_en.json";
import followupRefusedDosageEn from "./__fixtures__/answers/followup_refused_dosage_en.json";
import insightGeneratedEn from "./__fixtures__/answers/insight_generated_en.json";
import insightSyntheticEn from "./__fixtures__/answers/insight_synthetic_en.json";
import xss from "./__fixtures__/answers/xss.json";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function renderAnswer(fixture: unknown, answerKey = "test-key") {
  const answer = parseAnswer(fixture);
  return render(
    <I18nProvider>
      <EvidenceDrawerProvider>
        <AnswerRenderer answer={answer} answerKey={answerKey} />
      </EvidenceDrawerProvider>
    </I18nProvider>,
  );
}

describe("AnswerRenderer", () => {
  it("renders text nodes plus chips with the answer lang", () => {
    renderAnswer(insightGeneratedEn);
    const container = screen.getByTestId("answer-renderer");
    expect(container.getAttribute("lang")).toBe("en");
    expect(container.textContent).toContain("The model predicted Lung adenocarcinoma (LUAD)");
    expect(screen.getByTestId("cite-chip-1")).toHaveTextContent("[1]");
  });

  it("renders the xss fixture literally with no img element", () => {
    const { container } = renderAnswer(xss);
    expect(container.querySelector("img")).toBeNull();
    expect(container.textContent).toContain("<img src=x onerror=alert(1)>");
  });

  it("renders no chips for fallback and refused answers", () => {
    renderAnswer(followupFallbackEn);
    expect(screen.queryByTestId("cite-chip-1")).toBeNull();
    cleanup();
    renderAnswer(followupRefusedDosageEn);
    expect(screen.queryByTestId("cite-chip-1")).toBeNull();
  });

  it("renders unknown cites as plain text plus a warning", () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
    const dirty = structuredClone(insightGeneratedEn) as unknown as Record<string, unknown>;
    const blocks = dirty.blocks as Record<string, unknown>[];
    blocks[1] = { ...blocks[1], segments: [{ text: "see " }, { cite: [99] }] };
    renderAnswer(dirty);
    expect(screen.queryByTestId("cite-chip-99")).toBeNull();
    expect(screen.getByTestId("answer-renderer").textContent).toContain("[99]");
    expect(warn).toHaveBeenCalled();
    warn.mockRestore();
  });

  it("never renders raw fields", () => {
    const dirty = { ...insightGeneratedEn, raw_output_text: "RAW", matched_excerpt: "RAW" };
    renderAnswer(dirty);
    expect(screen.getByTestId("answer-renderer").textContent).not.toContain("RAW");
  });

  it("renders cite_model as a non-interactive tag and the synthetic watermark", () => {
    renderAnswer(insightSyntheticEn);
    const tag = screen.getByLabelText("Model result statement");
    expect(tag.tagName).not.toBe("BUTTON");
    expect(tag).toHaveTextContent("[M]");
    expect(screen.getByTestId("synthetic-watermark")).toBeDefined();
  });

  it("textContent normalises to flattenAnswerText", async () => {
    const { flattenAnswerText } = await import("./answerModel");
    const answer = parseAnswer(insightGeneratedEn);
    renderAnswer(insightGeneratedEn);
    const text = (screen.getByTestId("answer-renderer").textContent ?? "").replace(/\s+/g, " ").trim();
    for (const word of ["predicted", "adenocarcinoma", "typically"]) {
      expect(text).toContain(word);
    }
    expect(flattenAnswerText(answer)).toContain("adenocarcinoma");
  });
});

function Probe() {
  const { state } = useEvidenceDrawer();
  return <div data-testid="probe" data-open={String(state.open)} data-n={String(state.n)} />;
}

describe("AnswerRenderer drawer wiring", () => {
  it("chip click opens the provider at item n", () => {
    const answer = parseAnswer(insightGeneratedEn);
    render(
      <I18nProvider>
        <EvidenceDrawerProvider>
          <AnswerRenderer answer={answer} answerKey="key-1" />
          <Probe />
        </EvidenceDrawerProvider>
      </I18nProvider>,
    );
    expect(screen.getByTestId("probe").getAttribute("data-open")).toBe("false");
    fireEvent.click(screen.getByTestId("cite-chip-1"));
    expect(screen.getByTestId("probe").getAttribute("data-open")).toBe("true");
    expect(screen.getByTestId("probe").getAttribute("data-n")).toBe("1");
  });
});
